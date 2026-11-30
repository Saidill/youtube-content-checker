# YouTube Content Checker

**Is this YouTube video safe for children?** Paste a link and get an answer in ~4 seconds from a
deep-learning classifier trained on 40,044 labelled videos, backed by rule-based signals and an
LLM second opinion.

![CI](https://github.com/Saidill/youtube-content-checker/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.12-blue)
![TensorFlow](https://img.shields.io/badge/TensorFlow-2.19-orange)
![FastAPI](https://img.shields.io/badge/FastAPI-0.111-teal)
![Next.js](https://img.shields.io/badge/Next.js-14-black)

| | |
|---|---|
| **Best test accuracy** | 88.6 % (biLSTM) · ROC-AUC 0.941 (CNN-biLSTM-Attention) on 6,007 held-out videos |
| **Inference latency** | 6–18 ms per video on CPU (p50) |
| **End-to-end `/analyze`** | ~4 s cold, ~1.6 s with LLM cache — dominated by YouTube transcript fetch |
| **Training–serving parity** | Notebook test metrics reproduced to 4 decimals through the serving code |

![Result screen (wireframe)](docs/wireframes/wireframe-detection-result.png)

---

## What it does

1. Fetches the video's **title, tags, top-20 comments, description and transcript**
   (YouTube Data API v3 + `youtube-transcript-api`, falling back to `yt-dlp` auto-captions).
2. Classifies the concatenated text with one of **four sequence models** (biLSTM, CNN-biLSTM,
   biLSTM-Attention, CNN-biLSTM-Attention). Users can switch models live and compare.
3. Adds **interpretable rule-based signals**: context-aware Indonesian/English profanity
   detection with highlighting, risk categories (gambling, violence, adult, drugs, scam, horror),
   clickbait and suspicious-URL checks.
4. Asks **Gemini** for a structured second opinion: category, summary and a child-safety verdict
   with a recommended minimum age.

## Architecture

```mermaid
flowchart LR
    UI[Next.js UI] -->|POST /analyze| API[FastAPI]
    subgraph Fetch [parallel I/O]
        YT[YouTube Data API<br/>metadata + comments]
        TR[Transcript<br/>transcript-api → yt-dlp]
    end
    API --> Fetch
    Fetch --> TXT[Combined text<br/>title·tags·comments·desc·transcript]
    subgraph Analyse [concurrent]
        ML[Keras model<br/>clean → tokenize → head+tail 512<br/>threadpool]
        LLM[Gemini<br/>1 structured-output call<br/>TTL cache]
    end
    TXT --> ML
    TXT --> LLM
    TXT --> RULES[Profanity + risk rules]
    ML --> LOG[(SQLite<br/>prediction log)]
    LOG --> STATS[GET /stats<br/>drift + latency]
```

## Engineering highlights

**ML**
- Four architectures trained and compared on the same stratified split; the comparison,
  including an ensemble and validation-set threshold tuning, is in
  [docs/evaluation](docs/evaluation/README.md).
- **Head + tail truncation**: 59 % of videos exceed 512 tokens. Keeping the first and last 256
  tokens preserves the title/tags/comments *and* the end of the transcript.
- `scripts/evaluate.py` rebuilds the notebook split and scores it through the **same
  `predict_proba` the API uses**, proving there is no training–serving skew. It caught that the
  metrics shown in the UI were stale (from an older model version) — now fixed.
- Preprocessing re-implemented in NumPy (no TensorFlow import needed), with a unit test that
  checks parity against Keras `pad_sequences`.

**LLM**
- **One structured-output request** (`responseSchema`, validated with Pydantic) instead of three
  free-text prompts → ⅓ of the quota, one round-trip, no prose parsing.
- **Prompt-injection hardening**: comments and descriptions are untrusted, so they are wrapped in
  delimiters and a system instruction tells the model to treat them as data.
- Model fallback chain with exponential backoff on 429/5xx; TTL + LRU cache per video.
- The LLM never overrides the classifier — both are shown, so disagreements stay visible.

**Experiment tracking & model registry (MLflow)**
- `scripts/train.py` turns the notebooks into one repeatable command and logs hyperparameters,
  per-epoch train/val curves, test metrics, the confusion matrix and the model to MLflow.
- Each model is logged as a **pyfunc** artefact: Keras weights + tokenizer + the *same*
  preprocessing code the API uses, so `models:/youtube-child-safety-classifier@champion` gives
  identical predictions to the API (verified for all four versions).
- Registry with **champion / challenger** aliases: the four notebook models are versions 1–4
  (`@champion` = CNN-biLSTM-Attention); a newly trained model is registered as `@challenger` and
  promoted only after it beats the champion.
- Optional by design: the API still loads plain `.h5` files and does not depend on MLflow.

**Serving & MLOps**
- Async pipeline: YouTube calls run in parallel; TF inference (CPU-bound) runs in a threadpool
  *concurrently* with the LLM call. Per-stage timings are returned in `timings_ms`.
- Model warm-up at startup; thread-safe lazy loading of the other models.
- Every prediction logged to SQLite; `GET /stats` reports positive rate, mean probability and a
  probability histogram per model (cheap drift signals) plus p50/p95 latency per stage.
- Typed request/response schemas → complete OpenAPI docs at `/docs`; input validation
  (video-ID pattern, model allow-list — blocks path traversal, text length limits).
- 30 tests (API contract with faked services, LLM parsing/fallback/cache, monitoring,
  preprocessing parity), ruff, GitHub Actions CI, Docker + docker-compose.

## Results

Test set: 6,007 videos (2,446 inappropriate), threshold 0.5.

| Model | Accuracy | Macro F1 | ROC-AUC | CPU latency p50 |
|---|---|---|---|---|
| biLSTM | **0.8856** | **0.8821** | 0.9373 | 11.0 ms |
| CNN-biLSTM | 0.8783 | 0.8749 | 0.9378 | 6.1 ms |
| biLSTM-Attention | 0.8756 | 0.8728 | 0.9393 | 17.5 ms |
| CNN-biLSTM-Attention *(default)* | 0.8795 | 0.8761 | **0.9409** | 6.2 ms |
| Ensemble (mean of 4) | 0.8845 | 0.8813 | 0.9447 | ~4× |

Takeaway: the architectures are within one accuracy point. CNN/attention help ranking (AUC) and,
via pooling, halve latency, but not accuracy. See the [model card](docs/model-card.md) for
limitations and failure modes.

## Quick start

### Docker (recommended)

```bash
cp backend/.env.example backend/.env        # add YOUTUBE_API_KEY (+ GEMINI_API_KEY, optional)
# put tokenizer.pkl and the four .h5 files in backend/models/
docker compose up --build
```

UI: http://localhost:3000 · API docs: http://localhost:8000/docs

### Local

```bash
# backend
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn main:app --reload --port 8000

# frontend (new terminal)
cd frontend && npm install && npm run dev
```

API keys: [YouTube Data API v3](https://console.cloud.google.com) (required) and
[Gemini](https://aistudio.google.com/app/apikey) (optional — without it the LLM card is skipped).

Model files are not in git (≈ 190 MB). They are produced by the notebooks in `notebook/`
(`model.save(...)` and `pickle.dump(tokenizer, ...)` cells).

### Tests, lint, evaluation

```bash
cd backend
pytest                      # 30 tests, no API keys or model files needed
ruff check .
pip install -r requirements-eval.txt
python -m scripts.evaluate --data /path/to/output_final_dataset.xlsx
```

### Experiment tracking (MLflow, optional)

```bash
cd backend
pip install -r requirements-train.txt

# register the four trained models (no retraining) — uses docs/evaluation/results.json
python -m scripts.register_models

# browse runs, metrics and the registry at http://localhost:5000
mlflow ui --backend-store-uri sqlite:///mlflow.db

# retrain an architecture (GPU recommended), registered as @challenger
python -m scripts.train --arch cnn_bilstm_attention --data /path/to/dataset.xlsx --register
python -m scripts.register_models --promote <version>   # make it @champion

# use any registered version outside the API
python -c "import mlflow, pandas as pd; m = mlflow.pyfunc.load_model('models:/youtube-child-safety-classifier@champion'); print(m.predict(pd.DataFrame({'text': ['video edukasi anak']})))"
```

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/analyze` | Full pipeline for a video ID |
| `POST` | `/predict-only` | Re-score already fetched text with another model (fast model switching) |
| `POST` | `/predict-text` | Classify arbitrary text |
| `GET` | `/models` | Available models with test metrics |
| `GET` | `/stats` | Prediction monitoring (volume, positive rate, histogram, latency) |
| `GET` | `/health` | Liveness + which models are on disk / loaded |

```bash
curl -s localhost:8000/analyze -H 'content-type: application/json' \
  -d '{"video_id": "dQw4w9WgXcQ", "model_name": "cnn_bilstm_attention"}' | jq '.prediction, .timings_ms'
```

## Project structure

```
backend/
  app/
    api.py              routes, orchestration, timings
    config.py           settings + model registry (metrics)
    schemas.py          Pydantic request/response models
    monitoring.py       SQLite prediction log + /stats
    ml/                 preprocessing, model loading, inference,
                        architectures (training), MLflow pyfunc wrapper
    analysis/           rule-based profanity & risk features
    services/           YouTube, transcript, Gemini clients
  scripts/
    evaluate.py         offline evaluation through the serving path
    train.py            notebook training as a CLI, tracked in MLflow
    register_models.py  register trained models, champion/challenger aliases
  tests/
frontend/               Next.js 14 + TypeScript + Tailwind
notebook/               training notebooks (one per architecture, Kaggle GPU)
docs/
  evaluation/           results.json + analysis
  model-card.md
  refactoring-and-mlops.md
```

## Limitations & next steps

- Text only — no visual or audio signal. A frame-level vision model is the obvious next input.
- `train.py` is verified with a CPU smoke run; full retraining still happens on a GPU (Kaggle).
  The API could load `@champion` straight from the registry instead of `.h5` files.
- A multilingual transformer (e.g. IndoBERT / XLM-R) is a natural baseline to compare against
  the LSTM family.
- Token-level explanations (attention weights or occlusion) would make individual verdicts
  easier to trust.

*Built as an undergraduate thesis project. The UI is in Indonesian.*
