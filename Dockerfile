# syntax=docker/dockerfile:1
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    NUMBA_CACHE_DIR=/opt/headbop-numba NUMBA_CPU_NAME=generic HEADBOP_DATA_DIR=/tmp/headbop-ai \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMBA_NUM_THREADS=1
WORKDIR /app
COPY requirements-runtime.lock pyproject.toml README.md LICENSE ./
COPY headbop ./headbop
# A single installation layer also bounds disk use with VFS builders. Runtime
# excludes Playwright, pytest and lint tools; no compilers or build cache remain.
RUN --mount=type=secret,id=proxy_ca \
    apt-get update && apt-get install -y --no-install-recommends ffmpeg libsndfile1 \
    && rm -rf /var/lib/apt/lists/* \
    && if [ -f /run/secrets/proxy_ca ]; then export PIP_CERT=/run/secrets/proxy_ca; fi \
    && pip install --no-cache-dir -r requirements-runtime.lock \
    && pip install --no-cache-dir --no-deps . \
    && useradd --create-home --uid 10001 headbop \
    && mkdir -p /data /opt/headbop-numba \
    && chown headbop:headbop /data /opt/headbop-numba && chmod -R a+rX /app
USER headbop
# Compile the normal analysis path on the builder, not on the first visitor's CPU.
# Generic CPU targets permit cache reuse on a different runtime host.
RUN python -m headbop.warmup
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + (os.getenv('PORT') or '8000') + '/api/health', timeout=3)"]
# Render's origin is resolved in SecurityConfig; the application handles exact
# trusted proxy networks itself. Never let Uvicorn accept arbitrary forwarded IPs.
CMD ["sh", "-c", "exec uvicorn headbop.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --workers 1 --no-proxy-headers"]
