# syntax=docker/dockerfile:1
# One image for the API, the resume worker and the ML part (spaCy + sentence-transformers).
ARG PYTHON_VERSION=3.14
FROM python:${PYTHON_VERSION}-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/opt/hf

ARG INSTALL_OCR=true

WORKDIR /app

RUN if [ "$INSTALL_OCR" = "true" ]; then \
      apt-get update \
      && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
      && rm -rf /var/lib/apt/lists/*; \
    fi

COPY requirements.txt .
# CPU-only torch first (same approach as CI), then the pinned requirements.
# en_core_web_sm is installed from requirements.txt; the embedding model is
# downloaded here so the containers never need the network at run time.
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.14.0 \
 && pip install -r requirements.txt \
 && python -c "import spacy; spacy.load('en_core_web_sm')" \
 && python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"

ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

COPY . .

RUN useradd --create-home --uid 1000 app \
 && mkdir -p /app/app/uploads \
 && chown -R app:app /app/app/uploads /opt/hf
USER app

EXPOSE 8000
# Apply migrations on startup only when RUN_MIGRATIONS_ON_STARTUP=true (default true for single-container runs;
# Compose sets false and runs a dedicated one-shot migrate service before api/worker start).
CMD ["sh", "-c", "if [ \"${RUN_MIGRATIONS_ON_STARTUP:-true}\" = \"true\" ]; then alembic upgrade head; fi && exec uvicorn main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips=\"${UVICORN_FORWARDED_ALLOW_IPS:-127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16}\""]
