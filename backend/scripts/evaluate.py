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

from app.config import MODEL_REGISTRY
from app.ml.model_store import available_models
from app.ml.predictor import predict_proba
from scripts.common import REPO_ROOT, SEED, best_threshold, load_splits, metrics

OUT_DIR = REPO_ROOT / "docs" / "evaluation"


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

    _, (X_val, y_val), (X_test, y_test), n_rows = load_splits(args.data)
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
