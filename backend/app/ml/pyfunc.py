"""MLflow pyfunc wrapper: one self-contained artefact = Keras model + tokenizer + serving preprocessing.

Lets any registered version be loaded with
    mlflow.pyfunc.load_model("models:/youtube-child-safety-classifier@champion")
or served with `mlflow models serve`, using exactly the same preprocessing as the API.
"""
from __future__ import annotations

import mlflow.pyfunc


class ContentModerationModel(mlflow.pyfunc.PythonModel):
    """Input: DataFrame with a `text` column (or a list of strings). Output: P(inappropriate) per row."""

    def __getstate__(self):
        # MLflow may call load_context() (input-example validation) before pickling this object.
        # Never pickle the loaded Keras model/tokenizer: they are always reloaded from the artefacts.
        state = self.__dict__.copy()
        state.pop("model", None)
        state.pop("tokenizer", None)
        return state

    def load_context(self, context):
        import pickle

        import tensorflow as tf

        from app.ml.model_store import _attention_layer_cls

        with open(context.artifacts["tokenizer"], "rb") as f:
            self.tokenizer = pickle.load(f)  # noqa: S301 — artefact produced by our own training run
        self.model = tf.keras.models.load_model(
            context.artifacts["model"], custom_objects={"AttentionLayer": _attention_layer_cls()}, compile=False
        )

    def predict(self, context, model_input, params=None):
        from app.ml.preprocessing import clean_text, head_tail_truncate

        if hasattr(model_input, "columns"):
            col = "text" if "text" in model_input.columns else model_input.columns[0]
            texts = model_input[col].astype(str).tolist()
        else:
            texts = [str(t) for t in model_input]
        x = head_tail_truncate(self.tokenizer.texts_to_sequences([clean_text(t) for t in texts]))
        return self.model.predict(x, verbose=0).reshape(-1)
