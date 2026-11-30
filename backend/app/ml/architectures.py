"""Model architectures — copied 1:1 from the training notebooks (cell "Build Model").

Used by scripts/train.py. The serving code does not need this: it loads the saved .h5 files.
"""
from __future__ import annotations

HPARAMS = {
    "max_vocab": 30000,
    "max_len": 512,
    "embed_dim": 128,
    "cnn_filters": 128,
    "cnn_kernel": 5,
    "pool_size": 2,
    "lstm_units": 64,
    "dropout": 0.3,
    "spatial_dropout": 0.2,
    "learning_rate": 1e-4,
    "batch_size": 128,
    "epochs": 20,
    "early_stopping_patience": 5,
}
CLASS_WEIGHT = {0: 0.84, 1: 1.23}

# Registry name (= .h5 file name) → (uses CNN block, uses attention pooling)
ARCHITECTURES = {
    "bilstm_headtail_content_moderation": (False, False),
    "cnn_bilstm_content_moderation": (True, False),
    "bilstm_attention_content_moderation": (False, True),
    "cnn_bilstm_attention": (True, True),
}


def build_model(arch: str, hp: dict = HPARAMS):
    import tensorflow as tf
    from tensorflow.keras import layers

    from app.ml.model_store import _attention_layer_cls

    use_cnn, use_attention = ARCHITECTURES[arch]
    inputs = layers.Input(shape=(hp["max_len"],), name="input")
    x = layers.Embedding(hp["max_vocab"], hp["embed_dim"])(inputs)
    x = layers.SpatialDropout1D(hp["spatial_dropout"])(x)
    if use_cnn:
        x = layers.Conv1D(hp["cnn_filters"], hp["cnn_kernel"], activation="relu", padding="valid")(x)
        x = layers.MaxPooling1D(pool_size=hp["pool_size"])(x)
    x = layers.Bidirectional(
        layers.LSTM(hp["lstm_units"], return_sequences=use_attention, dropout=hp["dropout"])
    )(x)
    if use_attention:
        x = _attention_layer_cls()(name="attention")(x)
    x = layers.Dropout(hp["dropout"])(x)
    outputs = layers.Dense(1, activation="sigmoid")(x)

    model = tf.keras.Model(inputs, outputs, name=arch)
    model.compile(
        optimizer=tf.keras.optimizers.Adam(learning_rate=hp["learning_rate"]),
        loss="binary_crossentropy",
        metrics=["accuracy"],
    )
    return model
