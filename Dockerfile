FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/models/hf \
    RUKO_DB=/data/ruko.sqlite3 \
    RUKO_PRELOAD=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/* \
 && mkdir -p /data /models/hf
WORKDIR /app
COPY requirements.txt .
# CPU-only torch first so the image stays smaller than a CUDA wheel.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir -r requirements.txt
COPY backend backend
COPY frontend frontend
COPY scripts scripts
EXPOSE 8000
# Models (faster-whisper small, wav2vec2 spoof) lazy-download into /models on first start. No keys required.
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=8 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["uvicorn", "ruko.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]
