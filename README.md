# YouTube Content Checker

**Is this YouTube video safe for children?** Paste a link and get an answer in ~4 seconds from a
deep-learning classifier trained on 40,044 labelled videos, backed by rule-based signals and an
LLM second opinion.

![CI](https://github.com/Saidill/youtube-content-checker/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.12-blue)
![TensorFlow](https://img.shields.io/badge/TensorFlow-2.19-orange)
![FastAPI](https://img.shields.io/badge/FastAPI-0.111-teal)
![MLflow](https://img.shields.io/badge/MLflow-3.18-0194E2)
![Next.js](https://img.shields.io/badge/Next.js-14-black)

| | |
|---|---|
| **Best test accuracy** | 88.6 % (biLSTM) · ROC-AUC 0.941 (CNN-biLSTM-Attention) on 6,007 held-out videos |
| **Inference latency** | 6–18 ms per video on CPU (p50) |
| **End-to-end `/analyze`** | ~4 s cold, ~1.6 s with LLM cache — dominated by the YouTube transcript fetch |
| **Training–serving parity** | Notebook test metrics reproduced to 4 decimals through the serving code |
| **MLOps** | MLflow tracking + model registry (champion/challenger), prediction monitoring, CI, Docker |

![Result screen (wireframe)](docs/wireframes/wireframe-detection-result.png)

## Contents

- [What it does](#what-it-does)
- [Architecture](#architecture)
- [Dataset and models](#dataset-and-models)
- [Results](#results)
- [Engineering highlights](#engineering-highlights)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [API](#api)
- [Monitoring](#monitoring)
- [Experiment tracking and model registry (MLflow)](#experiment-tracking-and-model-registry-mlflow)
- [Testing and CI](#testing-and-ci)
- [Project structure](#project-structure)
- [Troubleshooting](#troubleshooting)
- [Limitations and next steps](#limitations-and-next-steps)
- [Ringkasan (Bahasa Indonesia)](#ringkasan-bahasa-indonesia)

---

## What it does

1. Fetches the video's **title, tags, top-20 comments, description and transcript**
   (YouTube Data API v3 + `youtube-transcript-api`, falling back to `yt-dlp` auto-captions).
2. Classifies the concatenated text with one of **four sequence models** (biLSTM, CNN-biLSTM,
   biLSTM-Attention, CNN-biLSTM-Attention). Users can switch models live and compare.
3. Adds **interpretable rule-based signals**: context-aware Indonesian/English profanity
   detection with highlighting, risk categories (gambling, violence, adult, drugs, scam, horror),
   clickbait and suspicious-URL checks.
4. Asks **Gemini** for a structured second opinion: category, summary and a child-safety verdict
   with a recommended minimum age.
5. Shows how long each pipeline stage took, and logs every prediction for monitoring.

## Architecture

```mermaid
flowchart LR
    UI[Next.js UI] -->|POST /analyze| API[FastAPI]
    subgraph Fetch [parallel I/O]
        YT[YouTube Data API<br/>metadata + comments]
        TR[Transcript<br/>transcript-api → yt-dlp]
    end
    API --> Fetch
    Fetch --> TXT[Combined text<br/>title·tags·comments·desc·transcript]
    subgraph Analyse [concurrent]
        ML[Keras model<br/>clean → tokenize → head+tail 512<br/>threadpool]
        LLM[Gemini<br/>1 structured-output call<br/>TTL cache]
    end
    TXT --> ML
    TXT --> LLM
    TXT --> RULES[Profanity + risk rules]
    ML --> LOG[(SQLite<br/>prediction log)]
    LOG --> STATS[GET /stats<br/>drift + latency]
```

Offline, the same preprocessing and model code is used for training, evaluation and the
model registry:

```mermaid
flowchart LR
    DS[(40k labelled videos)] --> SPLIT[Stratified split<br/>70/15/15, seed 42]
    SPLIT --> TRAIN[notebooks / scripts/train.py]
    TRAIN --> MLF[MLflow<br/>params · curves · metrics]
    TRAIN --> H5[.h5 + tokenizer]
    H5 --> EVAL[scripts/evaluate.py<br/>serving code path]
    EVAL --> REG[MLflow Model Registry<br/>@champion / @challenger]
    H5 --> API[FastAPI]
```

## Dataset and models

**Data.** 40,044 YouTube videos labelled *appropriate* (23,739) or *inappropriate* (16,305) for
children, mostly Indonesian and English. Text fields: title, tags, top-20 comments, description,
transcript. Split 70/15/15 (train/val/test), stratified, `random_state=42`; class weights
`{0: 0.84, 1: 1.23}`. The dataset is not included in this repository.

**Preprocessing** (identical in training and serving, `backend/app/ml/preprocessing.py`):
lower-case → URLs to `url` → strip non-alphanumerics → Keras tokenizer (30k vocab, fit on train
only) → **head + tail truncation** to 512 tokens. 59 % of videos are longer than 512 tokens
(median 792); keeping the first 256 and last 256 tokens preserves the title/tags/comments *and*
the end of the transcript.

**Architectures** (`backend/app/ml/architectures.py`, one notebook each in `notebook/`):

```
Embedding(30000, 128) → SpatialDropout1D(0.2)
  → [Conv1D(128, kernel 5) → MaxPool1D(2)]           CNN variants
  → Bidirectional(LSTM(64))
  → [additive self-attention pooling]                 attention variants
  → Dropout(0.3) → Dense(1, sigmoid)
```

Adam (lr 1e-4), batch 128, early stopping on validation loss (patience 5). Trained on Kaggle GPUs.
Details, intended use and failure modes: **[model card](docs/model-card.md)**.

## Results

![Model comparison](docs/images/model-comparison.png)

| Model | Accuracy | Macro F1 | ROC-AUC | Recall (inappropriate) | CPU latency p50 |
|---|---|---|---|---|---|
| biLSTM | **0.8856** | **0.8821** | 0.9373 | 0.8745 | 11.0 ms |
| CNN-biLSTM | 0.8783 | 0.8749 | 0.9378 | 0.8753 | 6.1 ms |
| biLSTM-Attention | 0.8756 | 0.8728 | 0.9393 | **0.8925** | 17.5 ms |
| CNN-biLSTM-Attention *(default)* | 0.8795 | 0.8761 | 0.9409 | 0.8786 | 6.2 ms |
| Ensemble (mean of 4) | 0.8845 | 0.8813 | **0.9447** | 0.8847 | ~4× |

Test set: 6,007 videos (2,446 inappropriate), threshold 0.5.

**What the numbers say**
- The four architectures are within one accuracy point of each other. CNN and attention layers
  improve ranking quality (ROC-AUC) and, because pooling halves the sequence, cut latency roughly
  in half — but they do not improve accuracy.
- **CNN-biLSTM-Attention is the default**: best single-model ROC-AUC and the lowest latency
  (tied with CNN-biLSTM), at −0.6 pt accuracy versus the biLSTM baseline.
- The ensemble has the best ROC-AUC but costs 4× the inference and does not beat biLSTM on
  accuracy; it is not used in the UI.
- Tuning the decision threshold on the validation set never improved test F1, so 0.5 is kept.

Full analysis and confusion matrices: [docs/evaluation](docs/evaluation/README.md).

## Engineering highlights

**ML**
- `scripts/evaluate.py` rebuilds the notebook split and scores it through the **same
  `predict_proba` the API uses**, proving there is no training–serving skew. It also caught that
  the metrics shown in the UI were stale (from an older model version); they are now fixed.
- Preprocessing re-implemented in NumPy (no TensorFlow import needed), with a unit test that
  checks parity against Keras `pad_sequences`.
- `train.py` rebuilds the notebook architectures; loading the trained weights into them gives
  identical outputs (verified for all four).

**LLM**
- **One structured-output request** (`responseSchema`, validated with Pydantic) instead of three
  free-text prompts → ⅓ of the quota, one round-trip, no prose parsing.
- **Prompt-injection hardening**: comments and descriptions are untrusted, so they are wrapped in
  delimiters and a system instruction tells the model to treat them as data.
- Model fallback chain with exponential backoff on 429/5xx; TTL + LRU cache per video; the API key
  is sent in a header, never in a URL.
- The LLM never overrides the classifier — both are shown, so disagreements stay visible.

**Serving**
- Async pipeline: YouTube calls run in parallel; TF inference (CPU-bound) runs in a threadpool
  *concurrently* with the LLM call. Per-stage timings are returned in `timings_ms`.
- Model warm-up at startup; thread-safe lazy loading of the other models.
- Typed request/response schemas → complete OpenAPI docs at `/docs`; input validation
  (video-ID pattern, model allow-list that blocks path traversal, text length limits).

**MLOps**
- MLflow experiment tracking and model registry with champion/challenger aliases.
- Prediction logging and drift signals (`GET /stats`).
- 30 tests, ruff, GitHub Actions CI (backend, frontend, Docker build), Docker + docker-compose.

## Quick start

You need: a **YouTube Data API v3 key** ([Google Cloud Console](https://console.cloud.google.com)
→ enable *YouTube Data API v3* → create an API key), optionally a **Gemini key**
([Google AI Studio](https://aistudio.google.com/app/apikey)), and the **model files**
(`tokenizer.pkl` + four `.h5`, ≈ 190 MB, produced by the notebooks' save cells) in
`backend/models/`:

```
backend/models/
├── tokenizer.pkl
├── bilstm_headtail_content_moderation.h5
├── cnn_bilstm_content_moderation.h5
├── bilstm_attention_content_moderation.h5
└── cnn_bilstm_attention.h5
```

### Docker

```bash
cp backend/.env.example backend/.env        # fill in the API keys
docker compose up --build
```

UI: http://localhost:3000 · API docs: http://localhost:8000/docs

### Local (Python 3.10+, Node 20+)

```bash
# backend
cd backend
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                  # fill in the API keys
uvicorn main:app --reload --port 8000

# frontend (second terminal)
cd frontend
npm install
npm run dev
```

Open http://localhost:3000, paste a YouTube URL (`watch?v=`, `youtu.be/`, `shorts/`) or an
11-character video ID, and press Enter. Switch models in the left panel to compare them on the
same video without re-fetching.

## Configuration

Set in `backend/.env` (see `backend/.env.example`):

| Variable | Default | Purpose |
|---|---|---|
| `YOUTUBE_API_KEY` | — | **Required.** YouTube Data API v3 |
| `GEMINI_API_KEY` | — | Optional. Without it the LLM card is skipped; the classifier still works |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated allowed origins |
| `MODELS_DIR` | `backend/models` | Location of `.h5` files and `tokenizer.pkl` |
| `WARMUP_ON_STARTUP` | `true` | Load the default model at startup |
| `GEMINI_MODELS` | `gemini-2.5-flash-lite,gemini-2.5-flash` | Fallback order |
| `GEMINI_CACHE_TTL_S` | `86400` | LLM result cache lifetime per video |
| `PREDICTION_LOG_PATH` | `backend/data/predictions.db` | SQLite prediction log; empty = disabled |
| `MLFLOW_TRACKING_URI` | `sqlite:///backend/mlflow.db` | Used by the training/registry scripts only |

Frontend: `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`).

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/analyze` | Full pipeline for a video ID |
| `POST` | `/predict-only` | Re-score already fetched text with another model (fast model switching) |
| `POST` | `/predict-text` | Classify arbitrary text |
| `GET` | `/models` | Available models with test metrics |
| `GET` | `/stats` | Prediction monitoring |
| `GET` | `/health` | Liveness, models on disk / loaded |
| `DELETE` | `/cache/{video_id}` | Drop the cached LLM result for a video |

```bash
curl -s localhost:8000/analyze -H 'content-type: application/json' \
  -d '{"video_id": "dQw4w9WgXcQ", "model_name": "cnn_bilstm_attention"}'
```

Response (abridged):

```json
{
  "prediction": {
    "label": 1, "label_text": "Inappropriate", "probability": 0.8593,
    "confidence": 0.7186, "confidence_label": "Sangat Yakin", "model_used": "cnn_bilstm_attention"
  },
  "ai": {
    "category": "Musik",
    "child_safety": { "verdict": "aman", "recommended_min_age": 7, "reason": "Video musik ..." },
    "llm_model": "gemini-2.5-flash-lite", "from_cache": false
  },
  "timings_ms": {
    "youtube_metadata": 267.0, "youtube_comments": 487.5, "transcript": 1761.3,
    "model_inference": 36.4, "llm": 2139.0, "total": 3927.2
  },
  "video": { "...": "..." }, "profanity": { "...": "..." }, "text_features": { "...": "..." }
}
```

This real response is also a known **false positive**: the classifier flags a well-known music
video while the LLM judges it safe — see the [model card](docs/model-card.md#limitations-and-known-failure-modes).

## Monitoring

Every prediction (model, probability, label, input length, per-stage latency) is written to
SQLite. `GET /stats?hours=168` summarises the window:

```json
{
  "total": 5,
  "per_model": [
    { "model": "cnn_bilstm_attention", "count": 2, "positive_rate": 1.0, "mean_probability": 0.8593 }
  ],
  "probability_histogram": [0, 0, 0, 0, 0, 0, 0, 1, 4, 0],
  "latency_ms": { "model_inference": { "p50": 175.0, "p95": 180.4, "n": 5 }, "total": { "...": "..." } }
}
```

A shift in a model's positive rate or probability histogram, compared with the test-set rate
(40.7 % inappropriate), is the cheapest early signal of data drift.

## Experiment tracking and model registry (MLflow)

MLflow is **optional**: the API serves the `.h5` files directly and does not need it. It is used
to track training runs and to version models.

![MLflow model registry](docs/images/mlflow-registry.png)

- **Tracking.** `scripts/train.py` is the notebooks as one command. It logs hyperparameters,
  per-epoch train/validation loss and accuracy, test metrics, the confusion matrix and the model.
- **Registry.** Model `youtube-child-safety-classifier` has the four notebook-trained models as
  versions 1–4. `@champion` points to the production model (CNN-biLSTM-Attention); a newly
  trained model is registered as `@challenger` and promoted only after it beats the champion.
- **One artefact per model.** Each version is an MLflow *pyfunc*: Keras weights + tokenizer + the
  serving preprocessing code, so it predicts exactly like the API (verified for all four).

```bash
cd backend
pip install -r requirements-train.txt

# register the four trained models — no retraining; uses docs/evaluation/results.json
python -m scripts.register_models

# dashboard (port 5000 is taken by AirPlay on macOS)
mlflow ui --backend-store-uri sqlite:///mlflow.db --port 5050

# retrain one architecture (GPU recommended) and register it as @challenger
python -m scripts.train --arch cnn_bilstm_attention --data /path/to/dataset.xlsx --register
# quick CPU smoke run
python -m scripts.train --arch cnn_bilstm --data /path/to/dataset.xlsx --limit 2000 --epochs 1

# promote a version after comparing it with the champion
python -m scripts.register_models --promote <version>
```

Use a registered model anywhere:

```python
import mlflow, pandas as pd

model = mlflow.pyfunc.load_model("models:/youtube-child-safety-classifier@champion")
model.predict(pd.DataFrame({"text": ["video edukasi belajar berhitung untuk anak"]}))
```

## Testing and CI

```bash
cd backend
pytest          # 30 tests — no API keys or model files needed
ruff check .

pip install -r requirements-eval.txt
python -m scripts.evaluate --data /path/to/output_final_dataset.xlsx   # ~2 min on CPU
python -m scripts.plot_results                                          # regenerate the chart
```

The tests cover the API contract (YouTube, transcript, LLM and model faked), LLM response
parsing / fallback on 429 / cache TTL and LRU, prediction-log aggregation, preprocessing parity
with Keras, the model registry, and a regression test for the MLflow wrapper.

GitHub Actions (`.github/workflows/ci.yml`) runs on every push and PR: ruff + pytest,
`tsc --noEmit` + `next build`, then builds both Docker images.

## Project structure

```
backend/
  app/
    api.py                routes, orchestration, timings
    config.py             settings + model registry (test metrics)
    schemas.py            Pydantic request/response models
    monitoring.py         SQLite prediction log + /stats
    ml/
      preprocessing.py    clean_text, head+tail truncation (shared by training and serving)
      model_store.py      thread-safe model/tokenizer loading
      predictor.py        text → probability, label, confidence
      architectures.py    the four architectures (training)
      pyfunc.py           MLflow model wrapper
    analysis/             rule-based profanity & risk features
    services/             YouTube, transcript, Gemini clients
  scripts/
    evaluate.py           offline evaluation through the serving path
    train.py              training CLI tracked in MLflow
    register_models.py    register models, champion/challenger aliases
    plot_results.py       results chart for this README
  tests/
frontend/                 Next.js 14 + TypeScript + Tailwind (UI in Indonesian)
notebook/                 training notebooks, one per architecture (Kaggle GPU)
docs/
  evaluation/             results.json + analysis
  model-card.md
  refactoring-and-mlops.md   refactor notes and MLOps maturity assessment
  images/  wireframes/  *.drawio  uat/
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| UI says *"Backend tidak dapat dihubungi"* | Start the backend; check `NEXT_PUBLIC_API_URL` and `CORS_ORIGINS` |
| `503 Tokenizer ... not found` | Put `tokenizer.pkl` and the `.h5` files in `backend/models/` (or set `MODELS_DIR`) |
| `/models` returns an empty list | File names must match the registry keys listed above |
| `/analyze` returns 500 and the log shows a YouTube `403` | API key invalid, quota exhausted, or *YouTube Data API v3* not enabled for the project |
| LLM card shows *"Gemini unavailable"* | Free-tier quota or rate limit; the classifier result is unaffected |
| Transcript method is `none` | Video has no captions; the prediction uses the other text fields |
| `docker build` times out on `pip install` | Slow connection while downloading TensorFlow (~600 MB); retry |
| `mlflow ui` fails on port 5000 (macOS) | Use `--port 5050` |

## Limitations and next steps

- **Text only**: no visual or audio signal. A frame-level vision model is the obvious next input.
- **Roughly 1 in 8 test videos is misclassified**; the UI therefore shows probabilities,
  confidence and an independent LLM opinion rather than a bare verdict.
- A multilingual transformer (e.g. IndoBERT / XLM-R) is a natural baseline to compare against
  the LSTM family — `train.py` + MLflow make that comparison a new run, not a new notebook.
- The API could load `@champion` straight from the registry instead of `.h5` files, and
  retraining could be triggered automatically from the drift signals in `/stats`.
- Token-level explanations (attention weights or occlusion) would make individual verdicts
  easier to trust.

---

## Ringkasan (Bahasa Indonesia)

Aplikasi untuk mengecek apakah sebuah video YouTube **layak ditonton anak**. Masukkan link video,
lalu sistem mengambil judul, tag, 20 komentar teratas, deskripsi, dan transcript, kemudian:

- mengklasifikasikan teksnya dengan salah satu dari **4 model deep learning** (biLSTM, CNN-biLSTM,
  biLSTM-Attention, CNN-biLSTM-Attention) yang dilatih pada **40.044 video**;
- mendeteksi kata kasar dan kategori risiko (judi, kekerasan, dewasa, narkoba, penipuan, horor);
- meminta **opini kedua dari Gemini** (kategori, ringkasan, dan usia minimum yang disarankan).

Akurasi terbaik di test set **88,6 %** (biLSTM); model default CNN-biLSTM-Attention punya
ROC-AUC tertinggi (0,941) dan inferensi ~6 ms. Proyek ini juga dilengkapi evaluasi yang bisa
direproduksi, MLflow (experiment tracking + model registry), monitoring prediksi, 30 unit test,
CI GitHub Actions, dan Docker.

Cara menjalankan: lihat [Quick start](#quick-start). Antarmuka aplikasi berbahasa Indonesia.

*Built as an undergraduate thesis project.*
