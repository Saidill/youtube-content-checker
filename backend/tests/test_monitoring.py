from app.monitoring import PredictionLog


def test_stats_aggregate_per_model():
    log = PredictionLog(":memory:")
    log.record(endpoint="analyze", model="m1", probability=0.9, label=1, text_chars=10,
               timings_ms={"model_inference": 40.0, "total": 900.0})
    log.record(endpoint="analyze", model="m1", probability=0.1, label=0, text_chars=10,
               timings_ms={"model_inference": 60.0, "total": 1100.0})
    log.record(endpoint="predict-text", model="m2", probability=1.0, label=1, text_chars=5)
    s = log.stats()
    assert s["total"] == 3
    m1 = next(m for m in s["per_model"] if m["model"] == "m1")
    assert m1 == {"model": "m1", "count": 2, "positive_rate": 0.5, "mean_probability": 0.5}
    assert s["probability_histogram"][9] == 2 and s["probability_histogram"][1] == 1
    assert s["latency_ms"]["model_inference"]["n"] == 2


def test_disabled_log_is_noop():
    log = PredictionLog("")
    log.record(endpoint="x", model="m", probability=0.5, label=0, text_chars=1)
    assert log.stats() == {"enabled": False}
