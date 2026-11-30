"""Register the four notebook-trained models in the MLflow Model Registry.

One run per architecture (tag stage=baseline) with the notebook hyperparameters, the test
metrics / tuned threshold / latency from docs/evaluation/results.json, and the model as a
pyfunc artefact. Each becomes a version of `youtube-child-safety-classifier`; the API's
DEFAULT_MODEL gets the alias "champion". Re-running skips architectures already registered.

Usage (from backend/):
    python -m scripts.evaluate --data ...        # produces docs/evaluation/results.json
    python -m scripts.register_models
    python -m scripts.register_models --promote 5   # move @champion to version 5
"""
from __future__ import annotations

import argparse
import json

import mlflow
from mlflow import MlflowClient

from app.config import DEFAULT_MODEL, MODEL_REGISTRY, MODELS_DIR, TOKENIZER_PATH
from app.ml.architectures import CLASS_WEIGHT, HPARAMS
from scripts.common import REPO_ROOT, SEED, flat_metrics
from scripts.mlflow_utils import EXPERIMENT, REGISTERED_MODEL, log_pyfunc_model, setup_mlflow

RESULTS = REPO_ROOT / "docs" / "evaluation" / "results.json"


def registered_archs(client: MlflowClient) -> dict[str, str]:
    try:
        versions = client.search_model_versions(f"name='{REGISTERED_MODEL}'")
    except mlflow.exceptions.MlflowException:
        return {}
    return {v.tags.get("arch"): v.version for v in versions if v.tags.get("stage") == "baseline"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--promote", help="registry version to alias as @champion")
    args = ap.parse_args()

    setup_mlflow()
    client = MlflowClient()
    if args.promote:
        client.set_registered_model_alias(REGISTERED_MODEL, "champion", args.promote)
        print(f"@champion → v{args.promote}")
        return

    report = json.loads(RESULTS.read_text())
    mlflow.set_experiment(EXPERIMENT)
    done = registered_archs(client)

    for arch, meta in MODEL_REGISTRY.items():
        if arch in done:
            print(f"skip {arch}: already v{done[arch]}")
            continue
        res = report["results"][arch]
        with mlflow.start_run(run_name=f"baseline-{arch}") as run:
            mlflow.set_tags({"arch": arch, "stage": "baseline", "trained_on": "Kaggle GPU (notebook)",
                             "notebook": meta["notebook"]})
            mlflow.log_params({**HPARAMS, "arch": arch, "seed": SEED, "class_weight": json.dumps(CLASS_WEIGHT),
                               "test_rows": report["split"]["test"], "truncation": "head+tail"})
            mlflow.log_metrics({
                **flat_metrics(res["test"], "test_"),
                **flat_metrics(res["test_at_tuned_threshold"], "test_tuned_"),
                "tuned_threshold": res["tuned_threshold"],
                "latency_p50_ms": res["latency_ms"]["p50"],
                "latency_p95_ms": res["latency_ms"]["p95"],
            })
            mlflow.log_artifact(str(RESULTS), "evaluation")
            notebook = REPO_ROOT / meta["notebook"]
            if notebook.exists():
                mlflow.log_artifact(str(notebook), "notebook")
            version = log_pyfunc_model(MODELS_DIR / f"{arch}.h5", TOKENIZER_PATH, register=True,
                                       tags={"arch": arch, "stage": "baseline", "source_run": run.info.run_id})
            done[arch] = version
            print(f"registered {arch} → v{version}")

    client.set_registered_model_alias(REGISTERED_MODEL, "champion", done[DEFAULT_MODEL])
    client.update_registered_model(
        REGISTERED_MODEL,
        description="Binary child-safety classifier for YouTube videos (text: title, tags, comments, "
        "description, transcript). Input: DataFrame with a `text` column. Output: P(inappropriate).",
    )
    print(f"@champion → v{done[DEFAULT_MODEL]} ({DEFAULT_MODEL})")


if __name__ == "__main__":
    main()
