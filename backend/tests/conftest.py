"""Test settings: must be applied before `app` is imported."""
import os

os.environ["WARMUP_ON_STARTUP"] = "0"
os.environ["PREDICTION_LOG_PATH"] = ":memory:"
os.environ["GEMINI_API_KEY"] = "test-key"
os.environ["YOUTUBE_API_KEY"] = "test-key"
