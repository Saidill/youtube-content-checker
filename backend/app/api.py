"""FastAPI routes. Logic lives in ml/, analysis/, services/ — this module only orchestrates."""
import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.requests import Request
from fastapi.responses import JSONResponse

from app.analysis.features import analyze_features
from app.analysis.profanity import detect_profanity
from app.config import CORS_ORIGINS, DEFAULT_MODEL, MODEL_REGISTRY, WARMUP_ON_STARTUP
from app.ml.model_store import ModelNotAvailable, available_models, loaded_models
from app.ml.predictor import predict
from app.monitoring import prediction_log
from app.schemas import (
    AnalyzeOut,
    AnalyzeReq,
    ModelsOut,
    PredictOnlyOut,
    PredictOnlyReq,
    PredictTextOut,
    TextReq,
)
from app.services import gemini
from app.services.transcript import fetch_transcript
from app.services.youtube import YouTubeError, fetch_comments, fetch_video

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
log = logging.getLogger("api")


def _warmup() -> None:
    """Load tokenizer + default model and run one dummy inference (builds the TF graph)."""
    t0 = time.perf_counter()
    try:
        predict("warmup", DEFAULT_MODEL)
        log.info("Warm-up done in %.1f s (%s)", time.perf_counter() - t0, DEFAULT_MODEL)
    except ModelNotAvailable as e:
        log.warning("Warm-up skipped: %s", e)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if WARMUP_ON_STARTUP:
        await run_in_threadpool(_warmup)
    yield


app = FastAPI(
    title="YouTube Content Checker API",
    version="2.0.0",
    description="Child-safety classification of YouTube videos with biLSTM-family models, "
    "rule-based signals and an LLM (Gemini) second opinion.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


@app.middleware("http")
async def access_log(request: Request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - t0) * 1000
    response.headers["X-Process-Time-Ms"] = f"{ms:.0f}"
    log.info("%s %s → %s in %.0f ms", request.method, request.url.path, response.status_code, ms)
    return response


@app.exception_handler(ModelNotAvailable)
async def _model_not_available(_: Request, e: ModelNotAvailable):
    return JSONResponse(status_code=503, content={"detail": str(e)})


@app.exception_handler(YouTubeError)
async def _youtube_error(_: Request, e: YouTubeError):
    return JSONResponse(status_code=e.status_code, content={"detail": str(e)})


def _validate_model(name: str) -> None:
    if name not in MODEL_REGISTRY:
        raise HTTPException(400, f"Unknown model '{name}'. Choices: {', '.join(MODEL_REGISTRY)}")


class _Timer:
    """Collects wall-clock duration of named pipeline stages."""

    def __init__(self):
        self.ms: dict[str, float] = {}
        self._t0 = time.perf_counter()

    async def run(self, name, aw):
        t = time.perf_counter()
        try:
            return await aw
        finally:
            self.ms[name] = round((time.perf_counter() - t) * 1000, 1)

    def total(self) -> dict[str, float]:
        return {**self.ms, "total": round((time.perf_counter() - self._t0) * 1000, 1)}


# ══════════════════════════════════════════════════════════════════════
#  ROUTES
# ══════════════════════════════════════════════════════════════════════

@app.get("/", include_in_schema=False)
def root():
    return {"status": "ok", "docs": "/docs"}


@app.get("/health", tags=["ops"])
def health():
    models = available_models()
    return {
        "status": "healthy" if models else "degraded",
        "models_available": models,
        "models_loaded": loaded_models(),
        "gemini_cache_size": gemini.cache_size(),
    }


@app.get("/stats", tags=["ops"])
def stats(hours: float = Query(24 * 7, gt=0, le=24 * 365)):
    """Prediction monitoring: volume, positive rate per model, probability histogram, latency."""
    return prediction_log.stats(since_hours=hours)


@app.get("/models", response_model=ModelsOut, tags=["models"])
def list_models():
    return {
        "default": DEFAULT_MODEL,
        "models": [
            {
                "id": name,
                "label": MODEL_REGISTRY[name]["label"],
                "description": MODEL_REGISTRY[name]["description"],
                "metrics": MODEL_REGISTRY[name]["metrics"],
                "is_default": name == DEFAULT_MODEL,
            }
            for name in available_models()
        ],
    }


@app.post("/analyze", response_model=AnalyzeOut, tags=["inference"])
async def analyze(req: AnalyzeReq):
    """Full pipeline: YouTube data → classifier + rule-based signals + LLM, in parallel where possible."""
    _validate_model(req.model_name)
    timer = _Timer()

    # 1. YouTube metadata, comments and transcript in parallel (I/O bound)
    video, comments, (transcript, transcript_method) = await asyncio.gather(
        timer.run("youtube_metadata", fetch_video(req.video_id)),
        timer.run("youtube_comments", fetch_comments(req.video_id)),
        timer.run("transcript", fetch_transcript(req.video_id)),
    )
    comment_texts = [c.display for c in comments]
    comments_text = " ".join(comment_texts)

    # Same field order as TEXT_COLS in the notebooks:
    # Title, Tags, Comments, Description, Transcript
    combined = " ".join(filter(None, [
        video.title, " ".join(video.tags), comments_text, video.description, transcript,
    ]))

    # 2. Classifier (CPU-bound TF → threadpool) and LLM (network) run concurrently
    prediction, (ai, from_cache) = await asyncio.gather(
        timer.run("model_inference", run_in_threadpool(predict, combined, req.model_name)),
        timer.run("llm", gemini.analyze_video_text(req.video_id, video.title, video.description, comments_text)),
    )

    # 3. Rule-based signals (fast, pure Python)
    profanity = detect_profanity(combined)
    features = analyze_features(video.title, video.description, comment_texts, transcript)
    timings = timer.total()

    prediction_log.record(
        endpoint="analyze", video_id=req.video_id, model=req.model_name,
        probability=prediction.probability, label=prediction.label,
        text_chars=len(combined), has_transcript=bool(transcript), timings_ms=timings,
    )

    transcript_preview = transcript[:500] + "..." if len(transcript) > 500 else transcript
    return {
        "video": {
            "id": video.id,
            "title": video.title,
            "channel": video.channel,
            "thumbnail": video.thumbnail,
            "published": video.published,
            "view_count": video.view_count,
            "like_count": video.like_count,
            "comment_count": video.comment_count,
            "description": video.description[:800],
            "tags": video.tags[:10],
            "embed_url": f"https://www.youtube.com/embed/{req.video_id}?rel=0&modestbranding=1",
            "watch_url": f"https://www.youtube.com/watch?v={req.video_id}",
            "transcript_info": transcript_preview or "Transcript tidak tersedia.",
            "transcript_method": transcript_method,
            "has_transcript": bool(transcript),
        },
        "prediction": prediction.to_dict(),
        "profanity": profanity,
        "text_features": features,
        "ai": {**ai, "from_cache": from_cache},
        "comments_preview": [c.original for c in comments[:5]],
        "combined_text": combined,
        "timings_ms": timings,
    }


@app.post("/predict-only", response_model=PredictOnlyOut, tags=["inference"])
def predict_only(req: PredictOnlyReq):
    """Switch model for an already analysed video — reuses combined_text, no re-fetch."""
    _validate_model(req.model_name)
    t0 = time.perf_counter()
    p = predict(req.combined_text, req.model_name)
    prediction_log.record(
        endpoint="predict-only", video_id=req.video_id, model=req.model_name,
        probability=p.probability, label=p.label, text_chars=len(req.combined_text),
        timings_ms={"model_inference": round((time.perf_counter() - t0) * 1000, 1)},
    )
    return {**p.to_dict(), "profanity": detect_profanity(req.combined_text)}


@app.post("/predict-text", response_model=PredictTextOut, tags=["inference"])
def predict_text(req: TextReq):
    """Classify arbitrary text (no YouTube fetch)."""
    _validate_model(req.model_name)
    p = predict(req.text, req.model_name)
    prediction_log.record(endpoint="predict-text", model=req.model_name, probability=p.probability,
                          label=p.label, text_chars=len(req.text))
    return {"label": p.label, "label_text": p.label_text, "probability": p.probability, "model_used": p.model_used}


@app.delete("/cache/{video_id}", tags=["ops"])
def clear_cache(video_id: str):
    if gemini.clear_cache(video_id):
        return {"message": f"Cache {video_id} cleared"}
    return {"message": "No cache entry"}
