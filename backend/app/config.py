"""Central configuration: paths, API keys, inference hyperparameters and the model registry."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


# ── API keys ───────────────────────────────────────────────────────────
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]

# ── Model artefacts ────────────────────────────────────────────────────
MODELS_DIR = Path(os.getenv("MODELS_DIR", BASE_DIR / "models"))
TOKENIZER_PATH = MODELS_DIR / "tokenizer.pkl"

# Must match the training notebooks (see the HYPERPARAMETER cell).
MAX_LEN = 512  # HEAD(256) + TAIL(256)
THRESHOLD = 0.5  # P(inappropriate) > THRESHOLD → label 1

# Confidence = |p - 0.5| * 2. Above this value the prediction is shown as "Sangat Yakin".
CONFIDENCE_THRESHOLD = 0.5

# Load the default model at startup so the first request does not pay the
# ~2–5 s model-load cost. Disable in tests / CI.
WARMUP_ON_STARTUP = _env_bool("WARMUP_ON_STARTUP", True)

# ── LLM (Gemini) ───────────────────────────────────────────────────────
GEMINI_MODELS = [m.strip() for m in os.getenv(
    "GEMINI_MODELS", "gemini-2.5-flash-lite,gemini-2.5-flash").split(",") if m.strip()]
GEMINI_TIMEOUT_S = float(os.getenv("GEMINI_TIMEOUT_S", "20"))
GEMINI_CACHE_TTL_S = int(os.getenv("GEMINI_CACHE_TTL_S", str(24 * 3600)))
GEMINI_CACHE_MAX = int(os.getenv("GEMINI_CACHE_MAX", "512"))

# ── Monitoring ─────────────────────────────────────────────────────────
# SQLite file where every prediction is logged. Set to "" to disable.
PREDICTION_LOG_PATH = os.getenv("PREDICTION_LOG_PATH", str(BASE_DIR / "data" / "predictions.db"))

# ── Model registry ─────────────────────────────────────────────────────
# Single source of model metadata. Metrics are the held-out TEST split
# (n = 6,007, stratified, random_state=42) printed by each notebook and
# re-checked by `scripts/evaluate.py`. Key = .h5 file name without extension.
MODEL_REGISTRY: dict[str, dict] = {
    "bilstm_headtail_content_moderation": {
        "label": "biLSTM",
        "description": "Bidirectional LSTM baseline — highest accuracy & F1",
        "metrics": {"accuracy": 0.8856, "f1_macro": 0.8821, "precision_macro": 0.8806,
                    "recall_macro": 0.8839, "roc_auc": 0.9373},
        "notebook": "notebook/bilstm.ipynb",
    },
    "cnn_bilstm_content_moderation": {
        "label": "CNN-biLSTM",
        "description": "Conv1D n-gram features feeding a biLSTM",
        "metrics": {"accuracy": 0.8783, "f1_macro": 0.8749, "precision_macro": 0.8727,
                    "recall_macro": 0.8778, "roc_auc": 0.9378},
        "notebook": "notebook/cnn-bilstm.ipynb",
    },
    "bilstm_attention_content_moderation": {
        "label": "biLSTM-Attention",
        "description": "biLSTM with additive self-attention pooling",
        "metrics": {"accuracy": 0.8756, "f1_macro": 0.8728, "precision_macro": 0.8699,
                    "recall_macro": 0.8783, "roc_auc": 0.9393},
        "notebook": "notebook/bilstm-attention.ipynb",
    },
    "cnn_bilstm_attention": {
        "label": "CNN-biLSTM-Attention",
        "description": "CNN + biLSTM + attention — highest ROC-AUC",
        "metrics": {"accuracy": 0.8795, "f1_macro": 0.8761, "precision_macro": 0.8738,
                    "recall_macro": 0.8793, "roc_auc": 0.9409},
        "notebook": "notebook/cnn-bilstm-attention.ipynb",
    },
}
DEFAULT_MODEL = "cnn_bilstm_attention"
