"""Inference: raw text → probability, label and confidence.

`predict_proba` is the single code path used by both the API and
`scripts/evaluate.py`, so offline metrics measure exactly what is served.
"""
from collections.abc import Sequence
from dataclasses import asdict, dataclass

import numpy as np

from app.config import CONFIDENCE_THRESHOLD, THRESHOLD
from app.ml.model_store import get_model, get_tokenizer
from app.ml.preprocessing import clean_text, head_tail_truncate


@dataclass
class Prediction:
    label: int
    label_text: str
    probability: float  # P(inappropriate)
    confidence: float  # |p - 0.5| * 2, range 0–1
    confidence_label: str
    model_used: str

    def to_dict(self) -> dict:
        return asdict(self)


def encode(texts: Sequence[str]) -> np.ndarray:
    """Clean → tokenize → head+tail truncate. Returns int32 array (n, MAX_LEN)."""
    seqs = get_tokenizer().texts_to_sequences([clean_text(t) for t in texts])
    return head_tail_truncate(seqs)


def predict_proba(texts: Sequence[str], model_name: str, batch_size: int = 64) -> np.ndarray:
    """P(inappropriate) for each text."""
    model = get_model(model_name)
    x = encode(texts)
    # predict_on_batch avoids the per-call overhead of model.predict() for single requests.
    if len(x) <= batch_size:
        return np.asarray(model.predict_on_batch(x)).reshape(-1)
    return model.predict(x, batch_size=batch_size, verbose=0).reshape(-1)


def to_prediction(prob: float, model_name: str) -> Prediction:
    label = int(prob > THRESHOLD)
    conf = abs(prob - 0.5) * 2
    return Prediction(
        label=label,
        label_text="Inappropriate" if label == 1 else "Appropriate",
        probability=round(prob, 4),
        confidence=round(conf, 4),
        confidence_label="Sangat Yakin" if conf > CONFIDENCE_THRESHOLD else "Tidak Yakin",
        model_used=model_name,
    )


def predict(text: str, model_name: str) -> Prediction:
    return to_prediction(float(predict_proba([text], model_name)[0]), model_name)
