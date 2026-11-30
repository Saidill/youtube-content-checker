# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TF_CPP_MIN_LOG_LEVEL=2 \
    MODELS_DIR=/app/models \
    PREDICTION_LOG_PATH=/app/data/predictions.db

WORKDIR /app
COPY requirements.txt .
RUN pip install --default-timeout=120 --retries 5 -r requirements.txt

COPY app ./app
COPY main.py .

# Model artefacts are NOT baked into the image: mount them at /app/models.
RUN useradd --create-home appuser && mkdir -p /app/models /app/data && chown -R appuser /app/data
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
