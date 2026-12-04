"""The production channel layer keeps an idle WebSocket alive.

channels-redis waits for messages with a blocking BRPOP; if the Redis socket's read timeout is not
longer than that wait, every quiet connection dies a few seconds after opening (the bug that made
one visitor count as several). Building the layer opens no connection, so this needs no Redis.
"""

import copy

from channels_redis.core import RedisChannelLayer
from django.test import SimpleTestCase

from config.settings import base


class ChannelLayerTests(SimpleTestCase):
    def test_read_timeout_outlasts_the_blocking_wait(self) -> None:
        # A copy: the layer keeps the host dicts it is given.
        layer = RedisChannelLayer(**copy.deepcopy(base.CHANNEL_LAYERS["default"]["CONFIG"]))
        for host in layer.hosts:
            self.assertGreater(host["socket_timeout"], layer.brpop_timeout)
