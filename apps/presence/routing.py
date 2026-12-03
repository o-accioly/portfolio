"""WebSocket routes, wrapped by `AllowedHostsOriginValidator` in `config/asgi.py`."""

from django.urls import path

from .consumers import PresenceConsumer

websocket_urlpatterns = [
    path("ws/presence/", PresenceConsumer.as_asgi()),
]
