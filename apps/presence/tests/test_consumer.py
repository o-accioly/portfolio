"""Live cursors over a real WebSocket, on the in-memory channel layer and store."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from unittest import mock

from channels.layers import channel_layers
from channels.routing import URLRouter
from channels.security.websocket import AllowedHostsOriginValidator, OriginValidator
from channels.testing import WebsocketCommunicator
from django.test import SimpleTestCase, override_settings

from apps.presence import protocol
from apps.presence.routing import websocket_urlpatterns
from apps.presence.store import reset_store

HOST = "presence.example"
ORIGIN = (b"origin", f"https://{HOST}".encode())
HOME = "/pt-br/"
PROJECT = "/en/projects/zipzap/"


def app() -> Any:
    return AllowedHostsOriginValidator(URLRouter(websocket_urlpatterns))


async def client(address: str = "203.0.113.7", origin: tuple[bytes, bytes] = ORIGIN) -> WebsocketCommunicator:
    communicator = WebsocketCommunicator(app(), "/ws/presence/", headers=[origin, (b"host", HOST.encode())])
    communicator.scope["client"] = (address, 50000)
    return communicator


async def joined(path: str = HOME, lang: str = "pt-br", **kwargs: Any) -> tuple[WebsocketCommunicator, dict]:
    communicator = await client(**kwargs)
    connected, _ = await communicator.connect()
    assert connected
    await communicator.send_json_to({"t": "join", "path": path, "lang": lang})
    hello = await until(communicator, "hello")
    return communicator, hello


async def until(communicator: WebsocketCommunicator, kind: str, timeout: float = 1) -> dict:
    """The next message of `kind`, skipping the counts that interleave with everything."""
    while True:
        message = await communicator.receive_json_from(timeout=timeout)
        if message["t"] == kind:
            return message


async def drain(communicator: WebsocketCommunicator, timeout: float = 0.2) -> list[dict]:
    messages = []
    while not await communicator.receive_nothing(timeout=timeout):
        messages.append(await communicator.receive_json_from())
    return messages


async def closed_with(communicator: WebsocketCommunicator) -> int:
    while True:
        output = await communicator.receive_output(timeout=1)
        if output["type"] == "websocket.close":
            return output["code"]


@override_settings(ALLOWED_HOSTS=[HOST])
class PresenceTests(SimpleTestCase):
    def setUp(self) -> None:
        reset_store()
        channel_layers.backends.clear()

    async def test_two_clients_see_each_others_moves(self) -> None:
        a, hello_a = await joined()
        b, hello_b = await joined()
        self.assertNotEqual(hello_a["id"], hello_b["id"])
        self.assertIn(hello_a["bus"], protocol.BUSES)
        self.assertIn(hello_a["name"], protocol.INSTRUMENTS)
        await drain(a)

        await b.send_json_to({"t": "move", "a": "projetos", "x": 0.25, "y": 0.75})
        move = await until(a, "move")
        self.assertEqual(
            move, {"t": "move", **{k: hello_b[k] for k in ("id", "bus", "name")}, "a": "projetos", "x": 0.25, "y": 0.75}
        )
        # The mover does not get its own position back.
        self.assertFalse([m for m in await drain(b) if m["t"] == "move"])
        await a.disconnect()
        await b.disconnect()

    async def test_counts_on_the_page_and_on_the_site(self) -> None:
        a, _ = await joined(HOME)
        self.assertEqual((await until(a, "room"))["here"], 1)
        b, _ = await joined("/en/", lang="en")  # same page in another language: same room
        c, _ = await joined(PROJECT, lang="en")
        messages = await drain(a)
        rooms = [m for m in messages if m["t"] == "room"]
        sites = [m for m in messages if m["t"] == "site"]
        self.assertEqual(rooms[-1]["here"], 2)
        self.assertEqual(sites[-1]["site"], 3)

        await a.send_json_to({"t": "ping"})
        room = await until(a, "room")
        self.assertEqual(room["here"], 2)
        self.assertEqual(len(room["ids"]), 2)
        self.assertEqual((await until(a, "site"))["site"], 3)
        for communicator in (a, b, c):
            await communicator.disconnect()

    async def test_leaving_is_broadcast(self) -> None:
        a, _ = await joined()
        b, hello_b = await joined()
        await drain(a)

        await b.send_json_to({"t": "leave"})
        self.assertEqual(await until(a, "hide"), {"t": "hide", "id": hello_b["id"]})

        await b.disconnect()
        self.assertEqual(await until(a, "left"), {"t": "left", "id": hello_b["id"]})
        room = await until(a, "room")
        self.assertEqual((room["here"], len(room["ids"])), (1, 1))
        await a.disconnect()

    async def test_rooms_are_isolated(self) -> None:
        a, _ = await joined(HOME)
        b, _ = await joined(PROJECT, lang="en")
        await drain(a)
        await b.send_json_to({"t": "move", "a": "", "x": 0.5, "y": 0.5})
        self.assertFalse([m for m in await drain(a) if m["t"] in {"move", "room"}])
        await a.disconnect()
        await b.disconnect()

    async def test_query_string_and_language_do_not_split_a_room(self) -> None:
        self.assertEqual(protocol.room_for("/pt-br/projects/zipzap/", "pt-br"), protocol.room_for(PROJECT, "en"))
        self.assertNotEqual(protocol.room_for(HOME, "pt-br"), protocol.room_for(PROJECT, "en"))
        self.assertEqual(protocol.room_for("/nowhere/", "en").key, protocol.ELSEWHERE)

    async def test_moves_above_the_rate_limit_are_dropped(self) -> None:
        a, _ = await joined()
        b, _ = await joined()
        await drain(a)
        for step in range(120):
            await b.send_json_to({"t": "move", "a": "", "x": step / 120, "y": 0.5})
        moves = [m for m in await drain(a, timeout=0.5) if m["t"] == "move"]
        self.assertGreaterEqual(len(moves), protocol.RATE_PER_SECOND - 2)
        self.assertLess(len(moves), protocol.RATE_PER_SECOND + 10)
        await a.disconnect()
        await b.disconnect()

    async def test_coordinates_are_clamped(self) -> None:
        a, _ = await joined()
        b, _ = await joined()
        await drain(a)
        await b.send_json_to({"t": "move", "a": "hero", "x": -3, "y": 1.23456789})
        move = await until(a, "move")
        self.assertEqual((move["x"], move["y"]), (0.0, 1.0))
        await a.disconnect()
        await b.disconnect()

    async def test_malformed_input_closes(self) -> None:
        bad = [
            "not json",
            json.dumps([1, 2]),
            json.dumps({"t": "move", "x": 0.1, "y": 0.1}),  # before join
            json.dumps({"t": "join", "path": "https://evil.example/", "lang": "pt-br"}),
            json.dumps({"t": "join", "path": HOME, "lang": "de"}),
            '{"t": "join", "path": "/pt-br/", "lang": NaN}',
        ]
        for text in bad:
            with self.subTest(text=text):
                communicator = await client()
                await communicator.connect()
                await communicator.send_to(text_data=text)
                self.assertEqual(await closed_with(communicator), protocol.CLOSE_MALFORMED)
                await communicator.disconnect()

        after_join = [
            {"t": "move", "a": "x", "x": "0.5", "y": 0.5},
            {"t": "move", "a": "x", "x": True, "y": 0.5},
            {"t": "move", "a": "<img src=x>", "x": 0.5, "y": 0.5},
            {"t": "dance"},
        ]
        for message in after_join:
            with self.subTest(message=message):
                communicator, _ = await joined()
                await communicator.send_json_to(message)
                self.assertEqual(await closed_with(communicator), protocol.CLOSE_MALFORMED)
                await communicator.disconnect()

    async def test_binary_frames_close(self) -> None:
        communicator = await client()
        await communicator.connect()
        await communicator.send_to(bytes_data=b"\x00\x01")
        self.assertEqual(await closed_with(communicator), protocol.CLOSE_MALFORMED)
        await communicator.disconnect()

    async def test_oversize_message_is_rejected(self) -> None:
        communicator, _ = await joined()
        padding = "x" * protocol.MAX_MESSAGE_CHARS
        await communicator.send_to(text_data=json.dumps({"t": "ping", "pad": padding}))
        self.assertEqual(await closed_with(communicator), protocol.CLOSE_TOO_BIG)
        await communicator.disconnect()

    async def test_connections_per_address_are_capped(self) -> None:
        with mock.patch.object(protocol, "MAX_PER_IP", 2):
            first, _ = await joined(address="198.51.100.1")
            second, _ = await joined(address="198.51.100.1")
            third = await client(address="198.51.100.1")
            await third.connect()
            self.assertEqual(await closed_with(third), protocol.CLOSE_TOO_MANY)
            await third.disconnect()
            elsewhere, _ = await joined(address="198.51.100.2")
            await first.disconnect()
            # A slot frees up as soon as a tab closes.
            fourth, _ = await joined(address="198.51.100.1")
            for communicator in (second, elsewhere, fourth):
                await communicator.disconnect()

    async def test_only_the_stage_is_relayed_on_a_full_page(self) -> None:
        with mock.patch.object(protocol, "MAX_STAGE", 1):
            a, _ = await joined()
            b, _ = await joined()
            await drain(a)
            await b.send_json_to({"t": "move", "a": "", "x": 0.5, "y": 0.5})
            self.assertFalse([m for m in await drain(a) if m["t"] == "move"])
            # Still counted, though.
            await a.send_json_to({"t": "ping"})
            room = await until(a, "room")
            self.assertEqual((room["here"], len(room["ids"])), (2, 1))
            await a.disconnect()
            await b.disconnect()

    async def test_silent_connection_is_closed(self) -> None:
        with (
            mock.patch.object(protocol, "JOIN_TIMEOUT", 0),
            mock.patch("apps.presence.consumers.WATCH_EVERY", 0.05),
        ):
            communicator = await client()
            await communicator.connect()
            self.assertEqual(await closed_with(communicator), protocol.CLOSE_TIMEOUT)
            await communicator.disconnect()

    async def test_foreign_or_missing_origin_is_refused(self) -> None:
        for headers in ([(b"origin", b"https://evil.example")], []):
            with self.subTest(headers=headers):
                communicator = WebsocketCommunicator(app(), "/ws/presence/", headers=headers)
                connected, _ = await communicator.connect()
                self.assertFalse(connected)
        communicator, _ = await joined()
        await communicator.disconnect()

    def test_asgi_application_validates_origin(self) -> None:
        from config.asgi import application

        self.assertIsInstance(application.application_mapping["websocket"], OriginValidator)


class StoreTests(SimpleTestCase):
    def test_ghosts_expire(self) -> None:
        from apps.presence.store import MemoryStore

        async def scenario() -> None:
            store = MemoryStore()
            await store.add("k", "a")
            await store.add("k", "b")
            store.sets["k"]["a"] -= protocol.MEMBER_TTL + 1
            self.assertEqual(await store.size("k"), 1)
            self.assertEqual(await store.members("k", 5), ["b"])
            self.assertTrue(await store.add("k", "a", cap=2))
            self.assertFalse(await store.add("k", "c", cap=2))

        asyncio.run(scenario())
