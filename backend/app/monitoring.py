"""Prediction logging and simple production monitoring (SQLite, stdlib only).

Every prediction is stored with its model, probability and latency. `/stats`
summarises them: request volume, positive rate and mean probability per model
(a shift in either is the cheapest signal of data drift), and latency
percentiles per pipeline stage.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from pathlib import Path

from app.config import PREDICTION_LOG_PATH

log = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS predictions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            REAL    NOT NULL,
    endpoint      TEXT    NOT NULL,
    video_id      TEXT,
    model         TEXT    NOT NULL,
    probability   REAL    NOT NULL,
    label         INTEGER NOT NULL,
    text_chars    INTEGER NOT NULL,
    has_transcript INTEGER,
    timings_ms    TEXT
);
CREATE INDEX IF NOT EXISTS idx_predictions_ts ON predictions(ts);
"""


class PredictionLog:
    def __init__(self, path: str):
        self.enabled = bool(path)
        self._lock = threading.Lock()
        if not self.enabled:
            return
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.executescript(_SCHEMA)

    def record(self, *, endpoint: str, model: str, probability: float, label: int, text_chars: int,
               video_id: str | None = None, has_transcript: bool | None = None,
               timings_ms: dict | None = None) -> None:
        if not self.enabled:
            return
        try:
            with self._lock, self._conn:
                self._conn.execute(
                    "INSERT INTO predictions (ts, endpoint, video_id, model, probability, label, text_chars,"
                    " has_transcript, timings_ms) VALUES (?,?,?,?,?,?,?,?,?)",
                    (time.time(), endpoint, video_id, model, probability, label, text_chars,
                     None if has_transcript is None else int(has_transcript),
                     json.dumps(timings_ms) if timings_ms else None),
                )
        except sqlite3.Error as e:  # monitoring must never break serving
            log.warning("Prediction log write failed: %s", e)

    def stats(self, since_hours: float = 24 * 7) -> dict:
        if not self.enabled:
            return {"enabled": False}
        since = time.time() - since_hours * 3600
        with self._lock:
            rows = self._conn.execute(
                "SELECT model, COUNT(*), AVG(label), AVG(probability) FROM predictions"
                " WHERE ts >= ? GROUP BY model ORDER BY COUNT(*) DESC", (since,)
            ).fetchall()
            timing_rows = self._conn.execute(
                "SELECT timings_ms FROM predictions WHERE ts >= ? AND timings_ms IS NOT NULL", (since,)
            ).fetchall()
            hist = self._conn.execute(
                "SELECT MIN(CAST(probability * 10 AS INTEGER), 9), COUNT(*) FROM predictions"
                " WHERE ts >= ? GROUP BY 1", (since,)
            ).fetchall()

        stages: dict[str, list[float]] = {}
        for (raw,) in timing_rows:
            for k, v in json.loads(raw).items():
                stages.setdefault(k, []).append(v)

        buckets = [0] * 10
        for b, c in hist:
            buckets[b] = c
        return {
            "enabled": True,
            "window_hours": since_hours,
            "total": sum(r[1] for r in rows),
            "per_model": [
                {"model": m, "count": n, "positive_rate": round(pos, 4), "mean_probability": round(p, 4)}
                for m, n, pos, p in rows
            ],
            "probability_histogram": buckets,  # 10 bins over [0, 1)
            "latency_ms": {k: _percentiles(v) for k, v in sorted(stages.items())},
        }


def _percentiles(values: list[float]) -> dict:
    s = sorted(values)

    def pct(q: float) -> float:
        return round(s[min(len(s) - 1, int(q * len(s)))], 1)

    return {"p50": pct(0.5), "p95": pct(0.95), "n": len(s)}


prediction_log = PredictionLog(PREDICTION_LOG_PATH)
