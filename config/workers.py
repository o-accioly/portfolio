"""Gunicorn worker for production: uvicorn with a small WebSocket frame limit.

The only WebSocket on the site carries live-cursor messages of under 100 bytes; uvicorn's default
accepts 16 MiB frames, which a script could use to make a worker buffer garbage. The consumer also
refuses anything over `apps.presence.protocol.MAX_MESSAGE_CHARS`, but by then the frame is already in memory.
"""

from uvicorn_worker import UvicornWorker


class PresenceUvicornWorker(UvicornWorker):
    CONFIG_KWARGS = {**UvicornWorker.CONFIG_KWARGS, "ws_max_size": 4096}
