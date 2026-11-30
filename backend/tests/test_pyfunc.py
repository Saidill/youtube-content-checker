import pickle

import pytest

pytest.importorskip("mlflow")


def test_pyfunc_never_pickles_loaded_model():
    """Regression: MLflow may call load_context() before pickling the wrapper (input-example
    validation). A pickled Keras model with a custom layer cannot be restored, so it must be dropped."""
    from app.ml.pyfunc import ContentModerationModel

    m = ContentModerationModel()
    m.model, m.tokenizer = object(), object()
    restored = pickle.loads(pickle.dumps(m))
    assert not hasattr(restored, "model") and not hasattr(restored, "tokenizer")


def test_architectures_match_registry():
    from app.config import MODEL_REGISTRY
    from app.ml.architectures import ARCHITECTURES

    assert set(ARCHITECTURES) == set(MODEL_REGISTRY)
