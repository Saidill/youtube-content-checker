"""Text preprocessing — MUST stay identical to the training notebooks.

If you change anything here, change the notebooks too (and vice versa) to
avoid training–serving skew. `scripts/evaluate.py` re-runs the notebook test
split through these functions, so any drift shows up as a metric mismatch.
"""
import re

import numpy as np

from app.config import MAX_LEN

_URL = re.compile(r"http\S+|www\S+")
_NON_ALNUM = re.compile(r"[^a-zA-Z0-9\s]")
_SPACES = re.compile(r"\s+")


def clean_text(t: object) -> str:
    if not isinstance(t, str):
        return ""
    t = t.lower()
    t = _URL.sub(" url ", t)
    t = _NON_ALNUM.sub(" ", t)
    return _SPACES.sub(" ", t).strip()


def head_tail_truncate(sequences: list[list[int]], max_len: int = MAX_LEN) -> np.ndarray:
    """Keep the first max_len//2 and last max_len//2 tokens, then post-pad with zeros.

    Equivalent to the notebook's `smart_truncate_head_tail` (which uses Keras
    `pad_sequences(padding="post", truncating="post")`), but in plain NumPy so
    preprocessing does not need TensorFlow. Parity is covered by a unit test.
    """
    half = max_len // 2
    out = np.zeros((len(sequences), max_len), dtype=np.int32)
    for i, seq in enumerate(sequences):
        if len(seq) > max_len:
            seq = seq[:half] + seq[-half:]
        out[i, : len(seq)] = seq
    return out
