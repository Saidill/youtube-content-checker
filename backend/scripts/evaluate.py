"""Offline evaluation through the *serving* code path.

Rebuilds the exact train/val/test split used in the notebooks
(stratified, random_state=42) and scores every registered model with
`app.ml.predictor.predict_proba` — the same function the API calls. If the
numbers match the notebooks, training and serving preprocessing agree.

It also reports:
  * a probability-averaging ensemble of all models,
  * the F1-optimal decision threshold, tuned on VALIDATION and reported on TEST,
  * single-request CPU latency (p50 / p95) per model.

Usage (from backend/):
    pip install -r requirements-eval.txt
    python -m scripts.evaluate --data /path/to/output_final_dataset.xlsx
"""
from __future__ import annotations

import argparse
import json
import platform
import time
from datetime import date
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

from app.config import MODEL_REGISTRY, THRESHOLD
from app.ml.model_store import available_models
from app.ml.predictor import predict_proba
from app.ml.preprocessing import clean_text

TEXT_COLS = ["Video Title", "Video Tags", "Top 20 Comments", "Video Description", "Transcript"]
SEED = 42
OUT_DIR = Path(__file__).resolve().parents[2] / "docs" / "evaluation"


def load_splits(path: Path):
    """Identical to notebook cells 'Load Dataset', 'Preprocessing' and 'Split'."""
    df = pd.read_excel(path)
    df["all_text"] = df[TEXT_COLS].fillna("").apply(
        lambda row: " ".join(c for c in (clean_text(str(v)) for v in row) if c), axis=1
    )
    df = df[df["all_text"].str.strip() != ""].reset_index(drop=True)
    X, y = df["all_text"].values, df["Label"].values
    X_tv, X_test, y_tv, y_test = train_test_split(X, y, test_size=0.15, random_state=SEED, stratify=y)
    _, X_val, _, y_val = train_test_split(X_tv, y_tv, test_size=15 / 85, random_state=SEED, stratify=y_tv)
    return (X_val, y_val), (X_test, y_test), len(df)


def metrics(y, prob, thr=THRESHOLD) -> dict:
    pred = (prob > thr).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred).ravel()
    return {
        "accuracy": round(accuracy_score(y, pred), 4),
        "f1_macro": round(f1_score(y, pred, average="macro"), 4),
        "precision_macro": round(precision_score(y, pred, average="macro"), 4),
        "recall_macro": round(recall_score(y, pred, average="macro"), 4),
        "recall_inappropriate": round(tp / (tp + fn), 4),
        "roc_auc": round(roc_auc_score(y, prob), 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }


def best_threshold(y, prob) -> float:
    grid = np.round(np.arange(0.20, 0.81, 0.01), 2)
    scores = [f1_score(y, (prob > t).astype(int), average="macro") for t in grid]
    return float(grid[int(np.argmax(scores))])


def latency_ms(model: str, texts, n: int) -> dict:
    predict_proba([texts[0]], model)  # warm-up
    times = []
    for t in texts[:n]:
        t0 = time.perf_counter()
        predict_proba([t], model)
        times.append((time.perf_counter() - t0) * 1000)
    return {"p50": round(float(np.percentile(times, 50)), 1), "p95": round(float(np.percentile(times, 95)), 1)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True, help="output_final_dataset.xlsx")
    ap.add_argument("--latency-samples", type=int, default=50)
    ap.add_argument("--limit", type=int, default=0, help="score only the first N val/test rows (smoke test)")
    args = ap.parse_args()

    (X_val, y_val), (X_test, y_test), n_rows = load_splits(args.data)
    if args.limit:
        n = args.limit
        X_val, y_val, X_test, y_test = X_val[:n], y_val[:n], X_test[:n], y_test[:n]
    print(f"dataset rows={n_rows}  val={len(X_val)}  test={len(X_test)}  positives(test)={int(y_test.sum())}")

    models = available_models()
    val_p, test_p, results = {}, {}, {}
    for m in models:
        t0 = time.perf_counter()
        val_p[m] = predict_proba(list(X_val), m, batch_size=256)
        test_p[m] = predict_proba(list(X_test), m, batch_size=256)
        thr = best_threshold(y_val, val_p[m])
        results[m] = {
            "label": MODEL_REGISTRY[m]["label"],
            "test": metrics(y_test, test_p[m]),
            "notebook": MODEL_REGISTRY[m]["metrics"],
            "tuned_threshold": thr,
            "test_at_tuned_threshold": metrics(y_test, test_p[m], thr),
            "latency_ms": latency_ms(m, list(X_test), args.latency_samples),
        }
        r = results[m]["test"]
        print(f"{m:40s} acc={r['accuracy']:.4f} f1={r['f1_macro']:.4f} auc={r['roc_auc']:.4f} "
              f"({time.perf_counter() - t0:.0f}s)")

    ens_val = np.mean([val_p[m] for m in models], axis=0)
    ens_test = np.mean([test_p[m] for m in models], axis=0)
    thr = best_threshold(y_val, ens_val)
    results["ensemble_mean"] = {
        "label": "Ensemble (mean of 4)",
        "test": metrics(y_test, ens_test),
        "tuned_threshold": thr,
        "test_at_tuned_threshold": metrics(y_test, ens_test, thr),
    }
    e = results["ensemble_mean"]["test"]
    print(f"{'ensemble_mean':40s} acc={e['accuracy']:.4f} f1={e['f1_macro']:.4f} auc={e['roc_auc']:.4f}")

    if args.limit:
        print("--limit set: results not written")
        return
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "date": date.today().isoformat(),
        "split": {"seed": SEED, "val": len(X_val), "test": len(X_test), "rows": n_rows},
        "hardware": f"{platform.machine()} / {platform.system()} (CPU)",
        "results": results,
    }
    (OUT_DIR / "results.json").write_text(json.dumps(report, indent=2))
    print(f"wrote {OUT_DIR / 'results.json'}")


if __name__ == "__main__":
    main()
