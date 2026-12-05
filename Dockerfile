# syntax=docker/dockerfile:1
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    NUMBA_CACHE_DIR=/tmp/numba HEADBOP_DATA_DIR=/tmp/headbop-ai \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libsndfile1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.lock ./
RUN --mount=type=secret,id=proxy_ca \
    if [ -f /run/secrets/proxy_ca ]; then export PIP_CERT=/run/secrets/proxy_ca; fi; \
    pip install --no-cache-dir -r requirements.lock
COPY pyproject.toml README.md LICENSE ./
COPY headbop ./headbop
RUN --mount=type=secret,id=proxy_ca \
    if [ -f /run/secrets/proxy_ca ]; then export PIP_CERT=/run/secrets/proxy_ca; fi; \
    pip install --no-cache-dir --no-deps .
RUN useradd --create-home --uid 10001 headbop && mkdir -p /data \
    && chown headbop:headbop /data && chmod -R a+rX /app
USER headbop
EXPOSE 8000
# Render provides PORT; local Docker and Compose keep port 8000.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + (os.getenv('PORT') or '8000') + '/api/health', timeout=3)"]
# Use Render's canonical HTTPS origin unless explicitly configured.
# Keep the existing single worker and conservative proxy trust policy.
CMD ["sh", "-c", "if [ -z \"${HEADBOP_PUBLIC_ORIGIN:-}\" ] && [ -n \"${RENDER_EXTERNAL_URL:-}\" ]; then export HEADBOP_PUBLIC_ORIGIN=\"$RENDER_EXTERNAL_URL\"; fi; exec uvicorn headbop.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --workers 1"]
