"""Load the .h5 models and the tokenizer once, then keep them in memory (lazy, thread-safe)."""
import logging
import pickle
import threading

from app.config import MODEL_REGISTRY, MODELS_DIR, TOKENIZER_PATH

log = logging.getLogger(__name__)

_models: dict = {}
_tokenizer = None
_lock = threading.Lock()  # requests run in a threadpool → avoid loading the same model twice


class ModelNotAvailable(Exception):
    pass


def available_models() -> list[str]:
    """Models that are in the registry AND whose .h5 file exists on disk."""
    return [name for name in MODEL_REGISTRY if (MODELS_DIR / f"{name}.h5").exists()]


def loaded_models() -> list[str]:
    return list(_models)


def get_tokenizer():
    global _tokenizer
    if _tokenizer is None:
        with _lock:
            if _tokenizer is None:
                if not TOKENIZER_PATH.exists():
                    raise ModelNotAvailable(f"Tokenizer '{TOKENIZER_PATH}' not found.")
                with open(TOKENIZER_PATH, "rb") as f:
                    _tokenizer = pickle.load(f)  # noqa: S301 — trusted local artefact
    return _tokenizer


def get_model(name: str):
    if name in _models:
        return _models[name]
    # Validate against the registry → prevents path traversal via model_name
    if name not in MODEL_REGISTRY:
        raise ModelNotAvailable(f"Model '{name}' is not registered.")
    path = MODELS_DIR / f"{name}.h5"
    if not path.exists():
        raise ModelNotAvailable(f"Model file '{path}' not found.")

    with _lock:
        if name not in _models:
            import tensorflow as tf

            log.info("Loading model %s", path)
            _models[name] = tf.keras.models.load_model(
                path, custom_objects={"AttentionLayer": _attention_layer_cls()}, compile=False
            )
    return _models[name]


_ATTENTION_CLS = None


def _attention_layer_cls():
    """Custom AttentionLayer — must match the definition in the attention notebooks."""
    global _ATTENTION_CLS
    if _ATTENTION_CLS is not None:
        return _ATTENTION_CLS

    import tensorflow.keras.backend as K
    from tensorflow.keras.layers import Layer

    class AttentionLayer(Layer):
        """Additive (Bahdanau-style) self-attention pooling: (batch, T, H) → (batch, H)."""

        def build(self, s):
            self.W = self.add_weight(name="att_w", shape=(s[-1], 1), initializer="glorot_uniform", trainable=True)
            self.b = self.add_weight(name="att_b", shape=(s[1], 1), initializer="zeros", trainable=True)
            super().build(s)

        def call(self, x):
            e = K.tanh(K.dot(x, self.W) + self.b)
            return K.sum(x * K.softmax(e, axis=1), axis=1)

        def compute_output_shape(self, s):
            return (s[0], s[-1])

    _ATTENTION_CLS = AttentionLayer
    return _ATTENTION_CLS
