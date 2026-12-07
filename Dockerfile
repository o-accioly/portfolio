# syntax=docker/dockerfile:1
# Multi-stage: dependencies build in `builder`, assets compile in `assets`, and the final images get
# only the OS layer (`os`), the virtualenv, the code and the collected static files. Two images come
# out of it, both run as an unprivileged user and neither carries an installer (pip, setuptools, wheel):
#   runtime: the site (web and migrate). No ffmpeg. The default target, so it stays the last stage.
#   worker:  `manage.py media_worker`, which converts uploaded videos: the same image plus ffmpeg.
# CI builds both once per commit on main and publishes them to GHCR; a release only promotes those
# digests (README, "Release"). Locally: `docker build --target runtime .` (or `--target worker`).
# GIT_SHA is the commit being built (CI passes `github.sha`); /health/ reports it, so the release
# workflow knows the new image is the one answering. It is public information, not a secret.

# Pinned by digest (reproducible builds); Dependabot (docker) proposes the new digest every week.
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH
WORKDIR /app

FROM base AS builder
RUN python -m venv "$VIRTUAL_ENV"
COPY requirements/production.lock.txt requirements/
# Exact versions, every file checked against its hash (pip-compile --generate-hashes). Then the
# installer leaves the virtualenv: nothing at runtime installs packages.
RUN pip install --no-deps --require-hashes -r requirements/production.lock.txt \
    && python -m pip uninstall -y pip setuptools wheel

FROM builder AS assets
COPY . .
# Tailwind's standalone CLI is downloaded here and discarded with this stage; static files are
# hashed and precompressed (.br/.gz) by WhiteNoise. The key exists only for these commands.
RUN DJANGO_SETTINGS_MODULE=config.settings.production \
    DJANGO_SECRET_KEY=build-only-never-served \
    DJANGO_ALLOWED_HOSTS=build DJANGO_CSRF_TRUSTED_ORIGINS=https://build \
    BACKSTAGE_TOTP_KEYS=build-only-never-used-for-2fa-0123456789abcdefghij \
    sh -c "python manage.py tailwind build && python manage.py collectstatic --noinput"

FROM base AS os
# The base image's own pip (and the wheels ensurepip would install) are not needed either.
RUN apt-get update && apt-get upgrade -y && apt-get clean && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall -y pip setuptools wheel \
    && rm -rf /usr/local/lib/python3.*/ensurepip/_bundled \
    && useradd --system --uid 1000 --no-create-home app
ENV DJANGO_SETTINGS_MODULE=config.settings.production

FROM os AS worker
# Debian's ffmpeg (libvpx, x264) for apps/projects/video.py; only this image has it. Installed before
# the code is copied, so a code change reuses this layer from the cache.
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && apt-get clean && rm -rf /var/lib/apt/lists/*
COPY --from=builder /opt/venv /opt/venv
# Code stays owned by root and read-only for the app user.
COPY . .
COPY --from=assets /app/staticfiles /app/staticfiles
ARG GIT_SHA=unknown
ENV APP_GIT_SHA=$GIT_SHA
USER app
HEALTHCHECK --interval=60s --timeout=10s --start-period=30s --retries=3 \
    CMD ["python", "manage.py", "media_worker", "--healthy"]
CMD ["python", "manage.py", "media_worker"]

FROM os AS runtime
COPY --from=builder /opt/venv /opt/venv
# Code stays owned by root and read-only for the app user.
COPY . .
COPY --from=assets /app/staticfiles /app/staticfiles
ARG GIT_SHA=unknown
ENV APP_GIT_SHA=$GIT_SHA
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8000/health/', headers={'Host': 'localhost'}), timeout=4)"]
# ASGI: gunicorn manages uvicorn workers (HTTP + WebSockets for the live cursors).
CMD ["sh", "-c", "python manage.py check --deploy && exec gunicorn config.asgi:application --config config/gunicorn.py"]
