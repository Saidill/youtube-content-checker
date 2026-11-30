"""Train one architecture with MLflow experiment tracking — the notebooks as a repeatable command.

Logs to MLflow: hyperparameters, dataset/split info, per-epoch train/val loss & accuracy,
test metrics (same `metrics()` as evaluate.py), the confusion matrix, and a pyfunc model
(Keras .h5 + tokenizer + serving preprocessing). With --register the model becomes a new
version in the Model Registry with alias "challenger"; promote it with
`python -m scripts.register_models --promote <version>` after comparing it to "champion".

Usage (from backend/):
    pip install -r requirements-train.txt
    python -m scripts.train --arch cnn_bilstm_attention --data /path/to/output_final_dataset.xlsx
    # quick smoke run on CPU:
    python -m scripts.train --arch cnn_bilstm --data ... --limit 2000 --epochs 1

The tracking store defaults to sqlite:///mlflow.db; open the UI with
    mlflow ui --backend-store-uri sqlite:///mlflow.db
"""
from __future__ import annotations

import argparse
import json
import pickle
import tempfile
import time
from pathlib import Path

import mlflow
import numpy as np

from app.ml.architectures import ARCHITECTURES, CLASS_WEIGHT, HPARAMS, build_model
from app.ml.preprocessing import head_tail_truncate
from scripts.common import SEED, flat_metrics, load_splits, metrics
from scripts.mlflow_utils import EXPERIMENT, REGISTERED_MODEL, log_pyfunc_model, setup_mlflow


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arch", choices=list(ARCHITECTURES), required=True)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--epochs", type=int, default=HPARAMS["epochs"])
    ap.add_argument("--limit", type=int, default=0, help="use only N training rows (smoke test)")
    ap.add_argument("--register", action="store_true", help="register as a new version, alias 'challenger'")
    args = ap.parse_args()

    import tensorflow as tf
    from tensorflow.keras.preprocessing.text import Tokenizer

    tf.keras.utils.set_random_seed(SEED)
    hp = {**HPARAMS, "epochs": args.epochs}

    (X_tr, y_tr), (X_val, y_val), (X_te, y_te), n_rows = load_splits(args.data)
    if args.limit:
        X_tr, y_tr = X_tr[: args.limit], y_tr[: args.limit]
        X_val, y_val = X_val[: args.limit // 4], y_val[: args.limit // 4]
        X_te, y_te = X_te[: args.limit // 4], y_te[: args.limit // 4]

    setup_mlflow()
    mlflow.set_experiment(EXPERIMENT)
    run_name = f"train-{args.arch}" + ("-smoke" if args.limit else "")
    with mlflow.start_run(run_name=run_name) as run:
        mlflow.set_tags({"arch": args.arch, "stage": "train", "smoke": str(bool(args.limit))})
        mlflow.log_params({**hp, "arch": args.arch, "seed": SEED, "class_weight": json.dumps(CLASS_WEIGHT),
                           "dataset_rows": n_rows, "train_rows": len(X_tr), "val_rows": len(X_val),
                           "test_rows": len(X_te), "truncation": "head+tail"})

        # Tokenizer is fit on TRAIN only (as in the notebooks)
        tok = Tokenizer(num_words=hp["max_vocab"], oov_token="<OOV>")  # noqa: S106 — not a password
        tok.fit_on_texts(X_tr)
        mlflow.log_param("vocab_size_full", len(tok.word_index))
        enc = lambda X: head_tail_truncate(tok.texts_to_sequences(X), hp["max_len"])  # noqa: E731
        Xtr, Xval, Xte = enc(X_tr), enc(X_val), enc(X_te)

        class LogEpoch(tf.keras.callbacks.Callback):
            def on_epoch_end(self, epoch, logs=None):
                mlflow.log_metrics({k: float(v) for k, v in (logs or {}).items()}, step=epoch + 1)

        model = build_model(args.arch, hp)
        t0 = time.perf_counter()
        hist = model.fit(
            Xtr, y_tr, validation_data=(Xval, y_val), epochs=hp["epochs"], batch_size=hp["batch_size"],
            class_weight=CLASS_WEIGHT, verbose=2,
            callbacks=[
                tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=hp["early_stopping_patience"],
                                                 restore_best_weights=True, verbose=1),
                LogEpoch(),
            ],
        )
        best_epoch = int(np.argmin(hist.history["val_loss"])) + 1
        mlflow.log_metrics({"best_epoch": best_epoch, "train_seconds": time.perf_counter() - t0})

        test = metrics(y_te, model.predict(Xte, batch_size=256, verbose=0).reshape(-1))
        mlflow.log_metrics(flat_metrics(test, "test_"))
        mlflow.log_dict(test, "test_metrics.json")
        print(f"[{args.arch}] best_epoch={best_epoch} test={test}")

        with tempfile.TemporaryDirectory() as tmp:
            h5, tok_path = Path(tmp) / f"{args.arch}.h5", Path(tmp) / "tokenizer.pkl"
            model.save(h5)
            with open(tok_path, "wb") as f:
                pickle.dump(tok, f)
            version = log_pyfunc_model(h5, tok_path, register=args.register,
                                       tags={"arch": args.arch, "source_run": run.info.run_id})
        if version:
            from mlflow import MlflowClient

            MlflowClient().set_registered_model_alias(REGISTERED_MODEL, "challenger", version)
            print(f"registered {REGISTERED_MODEL} v{version} as @challenger")
        print(f"run_id={run.info.run_id}")


if __name__ == "__main__":
    main()
