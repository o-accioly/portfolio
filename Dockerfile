# syntax=docker/dockerfile:1
# Multi-stage: dependencies build in `builder`, assets compile in `assets`, and `runtime` gets only
# the virtualenv, the code and the collected static files. Runs as an unprivileged user.

FROM python:3.14-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH
WORKDIR /app

FROM base AS builder
RUN python -m venv "$VIRTUAL_ENV"
COPY requirements/ requirements/
RUN pip install -r requirements/production.txt

FROM builder AS assets
COPY . .
# Tailwind's standalone CLI is downloaded here and discarded with this stage; static files are
# hashed and precompressed (.br/.gz) by WhiteNoise. The key exists only for these commands.
RUN DJANGO_SETTINGS_MODULE=config.settings.production \
    DJANGO_SECRET_KEY=build-only-never-served \
    DJANGO_ALLOWED_HOSTS=build DJANGO_CSRF_TRUSTED_ORIGINS=https://build \
    BACKSTAGE_TOTP_KEYS=build-only-never-used-for-2fa-0123456789abcdefghij \
    sh -c "python manage.py tailwind build && python manage.py collectstatic --noinput"

FROM base AS runtime
RUN apt-get update && apt-get upgrade -y && apt-get clean \
    && useradd --system --uid 1000 --no-create-home app
COPY --from=builder /opt/venv /opt/venv
# Code stays owned by root and read-only for the app user.
COPY . .
COPY --from=assets /app/staticfiles /app/staticfiles
ENV DJANGO_SETTINGS_MODULE=config.settings.production
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8000/health/', headers={'Host': 'localhost'}), timeout=4)"]
# ASGI: gunicorn manages uvicorn workers (HTTP + WebSockets for the live cursors).
CMD ["sh", "-c", "python manage.py check --deploy && exec gunicorn config.asgi:application --config config/gunicorn.py"]
