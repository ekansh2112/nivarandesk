# syntax=docker/dockerfile:1
# Render Free (512 MB). One Uvicorn worker. No PyTorch / sentence-transformers.
FROM python:3.12-slim-bookworm
WORKDIR /app
RUN useradd -r -u 1001 appuser
ENV PIP_NO_CACHE_DIR=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app
COPY pyproject.toml README.md LICENSE ./
COPY backend ./backend
COPY ingest ./ingest
COPY evals ./evals
COPY corpus/seed ./corpus/seed
COPY db ./db
RUN pip install --upgrade pip && pip install . && chown -R appuser:appuser /app
USER appuser
ARG PORT=10000
ENV PORT=$PORT
EXPOSE $PORT
# Bind 0.0.0.0:$PORT. Single worker to stay under 150 MB RSS on 512 MB.
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --timeout-keep-alive 30"]
