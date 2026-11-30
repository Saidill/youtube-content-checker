"""Dataset split and metrics shared by train.py, evaluate.py and register_models.py."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split

from app.config import THRESHOLD
from app.ml.preprocessing import clean_text

TEXT_COLS = ["Video Title", "Video Tags", "Top 20 Comments", "Video Description", "Transcript"]
SEED = 42
REPO_ROOT = Path(__file__).resolve().parents[2]


def load_splits(path: Path):
    """Identical to notebook cells 'Load Dataset', 'Preprocessing' and 'Split' (70/15/15, stratified).

    Returns ((X_train, y_train), (X_val, y_val), (X_test, y_test), n_rows).
    """
    df = pd.read_excel(path)
    df["all_text"] = df[TEXT_COLS].fillna("").apply(
        lambda row: " ".join(c for c in (clean_text(str(v)) for v in row) if c), axis=1
    )
    df = df[df["all_text"].str.strip() != ""].reset_index(drop=True)
    X, y = df["all_text"].values, df["Label"].values
    X_tv, X_test, y_tv, y_test = train_test_split(X, y, test_size=0.15, random_state=SEED, stratify=y)
    X_train, X_val, y_train, y_val = train_test_split(
        X_tv, y_tv, test_size=15 / 85, random_state=SEED, stratify=y_tv
    )
    return (X_train, y_train), (X_val, y_val), (X_test, y_test), len(df)


def metrics(y, prob, thr=THRESHOLD) -> dict:
    pred = (prob > thr).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {
        "accuracy": round(accuracy_score(y, pred), 4),
        "f1_macro": round(f1_score(y, pred, average="macro"), 4),
        "precision_macro": round(precision_score(y, pred, average="macro", zero_division=0), 4),
        "recall_macro": round(recall_score(y, pred, average="macro"), 4),
        "recall_inappropriate": round(tp / max(tp + fn, 1), 4),
        "roc_auc": round(roc_auc_score(y, prob), 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }


def flat_metrics(m: dict, prefix: str = "") -> dict[str, float]:
    """Numeric metrics only, for mlflow.log_metrics."""
    out = {f"{prefix}{k}": v for k, v in m.items() if isinstance(v, int | float)}
    out.update({f"{prefix}cm_{k}": v for k, v in m.get("confusion_matrix", {}).items()})
    return out


def best_threshold(y, prob) -> float:
    grid = np.round(np.arange(0.20, 0.81, 0.01), 2)
    scores = [f1_score(y, (prob > t).astype(int), average="macro") for t in grid]
    return float(grid[int(np.argmax(scores))])
