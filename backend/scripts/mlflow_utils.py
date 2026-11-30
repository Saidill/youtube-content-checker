"""MLflow setup and model logging shared by train.py and register_models.py."""
from __future__ import annotations

import os
from pathlib import Path

import mlflow
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parents[1]
EXPERIMENT = "youtube-child-safety"
REGISTERED_MODEL = "youtube-child-safety-classifier"
INPUT_EXAMPLE = pd.DataFrame({"text": ["video edukasi belajar berhitung untuk anak"]})


def setup_mlflow() -> str:
    """Local SQLite tracking store unless MLFLOW_TRACKING_URI points elsewhere (e.g. a team server)."""
    uri = os.getenv("MLFLOW_TRACKING_URI") or f"sqlite:///{BACKEND_DIR / 'mlflow.db'}"
    mlflow.set_tracking_uri(uri)
    return uri


def log_pyfunc_model(h5_path: Path, tokenizer_path: Path, register: bool, tags: dict | None = None) -> str | None:
    """Log Keras model + tokenizer as one pyfunc model in the active run. Returns the registry version or None."""
    from app.ml.pyfunc import ContentModerationModel

    info = mlflow.pyfunc.log_model(
        name="model",
        python_model=ContentModerationModel(),
        artifacts={"model": str(h5_path), "tokenizer": str(tokenizer_path)},
        code_paths=[str(BACKEND_DIR / "app")],
        input_example=INPUT_EXAMPLE,
        pip_requirements=[
            "tensorflow==2.19.0", "numpy==1.26.4", "pandas==2.2.3", "python-dotenv==1.0.1", "mlflow",
        ],
        registered_model_name=REGISTERED_MODEL if register else None,
    )
    version = getattr(info, "registered_model_version", None)
    if version and tags:
        client = mlflow.MlflowClient()
        for k, v in tags.items():
            client.set_model_version_tag(REGISTERED_MODEL, str(version), k, str(v))
    return str(version) if version else None
