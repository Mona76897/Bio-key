# --- BioKey V2 backend_service ---
# Build from the backend_service/ directory:
#   docker build -t biokey-backend .
# Or from repo root (to bundle exported .onnx models):
#   docker build -f backend_service/Dockerfile -t biokey-backend .

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BIOKEY_MODEL_DIR=/app/models \
    BIOKEY_SCORER_MODE=auto

WORKDIR /app

COPY backend_service/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend_service/app ./app
# Optional bundled ONNX artifacts (safe if empty; can also be overridden by volume mount / S3 sync)
COPY ml_engine/models ./models

RUN useradd --create-home biokey && chown -R biokey:biokey /app
USER biokey

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
