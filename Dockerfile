# Twiggy backend (FastAPI + MCP at /mcp + Genie), for Render or any container host.
# Build from the repo root:  docker build -t twiggy-backend .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_ENV=production PORT=8000

WORKDIR /srv/backend
COPY backend/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

# App code plus the committed dataset (backend/data/twiggy_genie_v1) the seed reads. No .env is copied:
# every key comes from the host's environment settings.
COPY backend/ ./
RUN useradd --create-home --uid 10001 twiggy && chown -R twiggy /srv
USER twiggy

EXPOSE 8000
# 1. migrations + the idempotent seed (upserts by id, so a restart changes nothing),
# 2. uvicorn behind the host's proxy: --proxy-headers makes request.url use the public https scheme.
#    Only the platform proxy can reach the container, so forwarded headers are trusted from any address.
CMD ["sh", "-c", "python -m app.seed && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*' --timeout-keep-alive 75"]
