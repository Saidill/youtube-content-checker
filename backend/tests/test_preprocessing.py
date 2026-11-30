from app.ml.preprocessing import clean_text, head_tail_truncate


def test_clean_text_sama_dengan_notebook():
    assert clean_text("Halo DUNIA!! cek https://x.com/abc ya") == "halo dunia cek url ya"
    assert clean_text(None) == ""


def test_head_tail_truncate_ambil_awal_dan_akhir():
    seq = list(range(1, 21))
    out = head_tail_truncate([seq], max_len=10)
    assert out.tolist() == [[1, 2, 3, 4, 5, 16, 17, 18, 19, 20]]


def test_head_tail_truncate_padding_di_belakang():
    out = head_tail_truncate([[7, 8]], max_len=5)
    assert out.tolist() == [[7, 8, 0, 0, 0]]


def test_head_tail_truncate_matches_keras_pad_sequences():
    """The NumPy implementation must equal the notebook's Keras-based one."""
    import random

    import numpy as np
    import pytest

    seq_mod = pytest.importorskip("tensorflow.keras.preprocessing.sequence")
    rnd = random.Random(0)
    for max_len in (512, 10, 7):
        half = max_len // 2
        seqs = [[rnd.randint(1, 999) for _ in range(n)] for n in (0, 1, 5, max_len - 1, max_len, max_len + 1, 3000)]
        ref = seq_mod.pad_sequences([s if len(s) <= max_len else s[:half] + s[-half:] for s in seqs],
                                    maxlen=max_len, padding="post", truncating="post")
        assert np.array_equal(head_tail_truncate(seqs, max_len), ref)
