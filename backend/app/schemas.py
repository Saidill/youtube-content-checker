"""API request/response schemas (Pydantic). They also drive the OpenAPI docs at /docs."""
from typing import Literal

from pydantic import BaseModel, Field

from app.config import DEFAULT_MODEL

VIDEO_ID = r"^[A-Za-z0-9_-]{11}$"
MAX_TEXT_CHARS = 200_000


class _Base(BaseModel):
    model_config = {"protected_namespaces": ()}  # allow fields starting with "model_"


# ── requests ───────────────────────────────────────────────────────────
class AnalyzeReq(_Base):
    video_id: str = Field(pattern=VIDEO_ID, examples=["dQw4w9WgXcQ"])
    model_name: str = DEFAULT_MODEL


class PredictOnlyReq(_Base):
    video_id: str | None = None  # unused, kept for backward compatibility
    model_name: str
    combined_text: str = Field(max_length=MAX_TEXT_CHARS)


class TextReq(_Base):
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    model_name: str = DEFAULT_MODEL


# ── responses ──────────────────────────────────────────────────────────
class PredictionOut(_Base):
    label: int
    label_text: Literal["Appropriate", "Inappropriate"]
    probability: float = Field(description="P(inappropriate)")
    confidence: float
    confidence_label: str
    model_used: str


class ProfanityOut(_Base):
    found: list[str]
    frequency: dict[str, int]
    count: int
    severity: Literal["clean", "mild", "moderate", "severe"]
    sentences: list[str]
    highlighted_text: str
    flagged_ambiguous: list[str]


class TextFeaturesOut(_Base):
    word_count: int
    detected_categories: dict[str, list[str]]
    has_suspicious_url: bool
    url_count: int
    is_clickbait_title: bool
    caps_ratio: float
    emoji_count: int
    comment_sentiment: str
    pos_neg_ratio: str
    risk_score: int
    risk_level: Literal["rendah", "sedang", "tinggi"]


class ChildSafetyOut(_Base):
    verdict: Literal["aman", "perlu_pendampingan", "tidak_aman"]
    recommended_min_age: int
    reason: str


class AiOut(_Base):
    category: str | None = None
    summary: str | None = None
    child_safety: ChildSafetyOut | None = None
    child_analysis: str | None = None
    llm_model: str | None = None
    error: str | None = None
    from_cache: bool = False


class VideoOut(_Base):
    id: str
    title: str
    channel: str
    thumbnail: str
    published: str
    view_count: str
    like_count: str
    comment_count: str
    description: str
    tags: list[str]
    embed_url: str
    watch_url: str
    transcript_info: str
    transcript_method: Literal["youtube-transcript-api", "yt-dlp", "none"]
    has_transcript: bool


class AnalyzeOut(_Base):
    video: VideoOut
    prediction: PredictionOut
    profanity: ProfanityOut
    text_features: TextFeaturesOut
    ai: AiOut
    comments_preview: list[str]
    combined_text: str
    timings_ms: dict[str, float] = Field(description="Wall-clock time per pipeline stage")


class PredictOnlyOut(PredictionOut):
    profanity: ProfanityOut


class PredictTextOut(_Base):
    label: int
    label_text: str
    probability: float
    model_used: str


class ModelMetrics(_Base):
    accuracy: float
    f1_macro: float
    precision_macro: float
    recall_macro: float
    roc_auc: float


class ModelInfoOut(_Base):
    id: str
    label: str
    description: str
    metrics: ModelMetrics
    is_default: bool


class ModelsOut(_Base):
    models: list[ModelInfoOut]
    default: str
