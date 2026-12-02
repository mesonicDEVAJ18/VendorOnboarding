# Vendor Onboarding on Render (issue 11.3): Python 3.12 + a pinned Tesseract for OCR.
# Native Python on Render can't install system packages, so the service runs this image.
FROM python:3.12-slim-bookworm

# Tesseract LSTM + English, pinned: the same image and version read a document the same way.
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr=5.3.0-2 tesseract-ocr-eng=1:4.1.0-2 \
 && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    TESSERACT_CMD=tesseract \
    OMP_THREAD_LIMIT=1

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .

# collectstatic needs settings that import cleanly; the real values come from Render's env.
RUN SECRET_KEY=build DATABASE_URL=postgres://build@localhost/build python manage.py collectstatic --noinput

EXPOSE 10000
# OCR runs inside the request that reads the inbox (up to OCR_TIMEOUT s a file), so gunicorn's
# worker timeout is longer than the default 30 s. The seed steps on deploy belong to #16.
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn config.wsgi --bind 0.0.0.0:${PORT:-10000} --workers 2 --timeout 120"]
