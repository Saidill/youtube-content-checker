"""API contract tests. External services and the TF model are faked, so these run without keys or model files."""
import pytest
from fastapi.testclient import TestClient

import app.api as api
from app.config import DEFAULT_MODEL, MODEL_REGISTRY
from app.ml.predictor import to_prediction
from app.services.youtube import Comment, VideoMeta

VID = "dQw4w9WgXcQ"


@pytest.fixture
def client(monkeypatch):
    async def fake_video(video_id):
        return VideoMeta(id=video_id, title="Belajar berhitung", description="video edukasi anak", tags=["anak"])

    async def fake_comments(video_id):
        return [Comment(display="bagus &amp; seru", original="bagus & seru")]

    async def fake_transcript(video_id):
        return "satu dua tiga", "youtube-transcript-api"

    async def fake_llm(video_id, title, description, comments_text):
        return {"category": "Edukasi", "summary": "Ringkasan.",
                "child_safety": {"verdict": "aman", "recommended_min_age": 3, "reason": "Edukatif."},
                "child_analysis": "Aman (usia 3+). Edukatif.", "llm_model": "fake"}, False

    seen = {}

    def fake_predict(text, model_name):
        seen["text"] = text
        return to_prediction(0.12, model_name)

    monkeypatch.setattr(api, "fetch_video", fake_video)
    monkeypatch.setattr(api, "fetch_comments", fake_comments)
    monkeypatch.setattr(api, "fetch_transcript", fake_transcript)
    monkeypatch.setattr(api.gemini, "analyze_video_text", fake_llm)
    monkeypatch.setattr(api, "predict", fake_predict)
    monkeypatch.setattr(api, "available_models", lambda: list(MODEL_REGISTRY))
    c = TestClient(api.app)
    c.seen = seen
    return c


def test_analyze_full_pipeline(client):
    r = client.post("/analyze", json={"video_id": VID})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["prediction"]["label_text"] == "Appropriate"
    assert body["prediction"]["model_used"] == DEFAULT_MODEL
    assert body["ai"]["child_safety"]["verdict"] == "aman"
    assert body["comments_preview"] == ["bagus & seru"]
    assert {"youtube_metadata", "transcript", "model_inference", "llm", "total"} <= body["timings_ms"].keys()
    # Model input follows the notebook column order: title, tags, comments, description, transcript
    assert client.seen["text"] == "Belajar berhitung anak bagus &amp; seru video edukasi anak satu dua tiga"


def test_analyze_rejects_bad_video_id(client):
    assert client.post("/analyze", json={"video_id": "../etc"}).status_code == 422


def test_unknown_model_rejected(client):
    r = client.post("/predict-text", json={"text": "halo", "model_name": "../../evil"})
    assert r.status_code == 400


def test_predict_only_and_text(client):
    r = client.post("/predict-only", json={"model_name": DEFAULT_MODEL, "combined_text": "dasar bangsat"})
    assert r.status_code == 200
    assert r.json()["profanity"]["frequency"] == {"bangsat": 1}
    r = client.post("/predict-text", json={"text": "halo"})
    assert r.json()["probability"] == 0.12


def test_models_lists_metrics(client):
    body = client.get("/models").json()
    assert body["default"] == DEFAULT_MODEL
    assert len(body["models"]) == len(MODEL_REGISTRY)
    assert all(0 < m["metrics"]["roc_auc"] <= 1 for m in body["models"])


def test_stats_counts_predictions(client):
    before = client.get("/stats").json()["total"]
    client.post("/predict-text", json={"text": "halo"})
    after = client.get("/stats").json()
    assert after["total"] == before + 1
    assert sum(after["probability_histogram"]) == after["total"]


def test_model_not_available_returns_503(client, monkeypatch):
    from app.ml.model_store import ModelNotAvailable

    def boom(text, model_name):
        raise ModelNotAvailable("missing")

    monkeypatch.setattr(api, "predict", boom)
    assert client.post("/predict-text", json={"text": "halo"}).status_code == 503
