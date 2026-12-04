"""The production channel layer keeps an idle WebSocket alive.

channels-redis waits for messages with a blocking BRPOP; if the Redis socket's read timeout is not
longer than that wait, every quiet connection dies a few seconds after opening (the bug that made
one visitor count as several).
"""

import asyncio
import copy

from channels_redis.core import RedisChannelLayer
from django.test import SimpleTestCase

from config.settings import base


class ChannelLayerTests(SimpleTestCase):
    def layer(self) -> RedisChannelLayer:
        # A copy: the layer keeps the host dicts it is given, and the second test changes them.
        return RedisChannelLayer(**copy.deepcopy(base.CHANNEL_LAYERS["default"]["CONFIG"]))

    def test_read_timeout_outlasts_the_blocking_wait(self) -> None:
        layer = self.layer()
        (host,) = layer.hosts
        self.assertGreater(host["socket_timeout"], layer.brpop_timeout)

    def test_an_idle_receive_outlives_one_blocking_wait(self) -> None:
        async def scenario() -> dict:
            layer = self.layer()
            layer.brpop_timeout = 1  # a short wait keeps the test fast; the margin is what matters
            for host in layer.hosts:
                host["socket_timeout"] = 2
            channel = await layer.new_channel()

            async def later() -> None:
                await asyncio.sleep(3)  # longer than the wait and the read timeout together
                await layer.send(channel, {"type": "ping"})

            sender = asyncio.create_task(later())
            try:
                return await asyncio.wait_for(layer.receive(channel), 10)
            finally:
                await sender
                await layer.flush()

        self.assertEqual(asyncio.run(scenario()), {"type": "ping"})
