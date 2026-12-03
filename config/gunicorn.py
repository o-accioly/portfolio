"""Gunicorn running uvicorn workers (ASGI). Tunable through the environment."""

import os

bind = "0.0.0.0:8000"
# Uvicorn worker with WebSocket frames capped at 4 KiB (uvicorn defaults to 16 MiB): the live
# cursors never send more than a few hundred bytes.
worker_class = "apps.presence.worker.PresenceUvicornWorker"
workers = int(os.environ.get("GUNICORN_WORKERS", "2"))
# WebSockets stay open: with uvicorn the timeout only applies to the worker heartbeat.
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "60"))
graceful_timeout = 30
keepalive = 5
# Recycle workers now and then so a slow leak never grows unbounded.
max_requests = int(os.environ.get("GUNICORN_MAX_REQUESTS", "5000"))
max_requests_jitter = 500
accesslog = "-"
errorlog = "-"
control_socket_disable = True
forwarded_allow_ips = "*"  # Traefik sits in front, on the private Docker network
