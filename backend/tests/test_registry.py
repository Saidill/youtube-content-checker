from app.config import DEFAULT_MODEL, MODEL_REGISTRY

KEYS = {"accuracy", "f1_macro", "precision_macro", "recall_macro", "roc_auc"}


def test_registry_is_complete():
    assert DEFAULT_MODEL in MODEL_REGISTRY
    for meta in MODEL_REGISTRY.values():
        assert meta["metrics"].keys() == KEYS
        assert all(0.5 < v < 1 for v in meta["metrics"].values())
