"""Live cursors: one WebSocket per open page, anonymous, gone when the page closes.

The connection gets a random id, a bus colour and an instrument name; nothing about the visitor
is read, stored or sent. Membership lives in `store` (Redis in production, so counts are right
across worker processes); pointer positions are relayed and never kept.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from channels.generic.websocket import AsyncJsonWebsocketConsumer

from . import protocol
from .protocol import Peer, ProtocolError, Room, TooBigError
from .store import address_set, get_store, room_set, site_set, stage_set

WATCH_EVERY = 5  # seconds between watchdog checks


class TokenBucket:
    """`rate` messages per second sustained, `rate` in a burst; the rest is dropped."""

    def __init__(self, rate: float) -> None:
        self.rate = rate
        self.tokens = rate
        self.stamp = time.monotonic()

    def take(self) -> bool:
        now = time.monotonic()
        self.tokens = min(self.rate, self.tokens + (now - self.stamp) * self.rate)
        self.stamp = now
        if self.tokens < 1:
            return False
        self.tokens -= 1
        return True


class PresenceConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self) -> None:
        self.peer = Peer.new()
        self.store = get_store()
        self.address = address_set(protocol.address_key(self.scope))
        self.room: Room | None = None
        self.on_stage = False
        self.stage_tried = 0.0
        self.bucket = TokenBucket(protocol.RATE_PER_SECOND)
        self.dropped = 0
        self.opened = self.heard = time.monotonic()
        self.admitted = False
        self.closing = False
        self.watchdog: asyncio.Task | None = None

        await self.accept()
        self.admitted = await self.store.add(self.address, self.peer.id, cap=protocol.MAX_PER_IP)
        if not self.admitted or not await self.store.add(site_set(), self.peer.id, cap=protocol.MAX_SITE):
            await self._close(protocol.CLOSE_TOO_MANY)
            return
        self.watchdog = asyncio.create_task(self._watch())

    async def disconnect(self, code: int) -> None:
        if self.watchdog:
            self.watchdog.cancel()
            self.watchdog = None
        peer_id = self.peer.id
        if self.admitted:
            await self.store.discard(self.address, peer_id)
            await self.store.discard(site_set(), peer_id)
            self.admitted = False
        room, self.room = self.room, None
        if room is None:
            return
        await self.store.discard(room_set(room.digest), peer_id)
        await self.store.discard(stage_set(room.digest), peer_id)
        await self.channel_layer.group_discard(room.group, self.channel_name)
        await self.channel_layer.group_discard(protocol.SITE_GROUP, self.channel_name)
        await self.channel_layer.group_send(room.group, {"type": "peer.left", "id": peer_id})
        await self._broadcast_counts(room)

    # --- Incoming ------------------------------------------------------------------------------

    async def receive(self, text_data: str | None = None, bytes_data: bytes | None = None, **kwargs: Any) -> None:
        if self.closing:
            return
        try:
            content = protocol.decode(text_data, bytes_data)
        except TooBigError:
            await self._close(protocol.CLOSE_TOO_BIG)
            return
        except ProtocolError:
            await self._close(protocol.CLOSE_MALFORMED)
            return
        if not self.bucket.take():
            self.dropped += 1
            return
        self.heard = time.monotonic()
        try:
            await self.receive_json(content)
        except ProtocolError:
            await self._close(protocol.CLOSE_MALFORMED)

    async def receive_json(self, content: dict[str, Any], **kwargs: Any) -> None:
        kind = content["t"]
        if self.room is None:
            if kind != "join":
                raise ProtocolError("join first")
            await self._join(*protocol.parse_join(content))
        elif kind == "move":
            await self._move(protocol.parse_move(content))
        elif kind == "leave":
            if self.on_stage:
                await self.channel_layer.group_send(self.room.group, {"type": "peer.hide", "id": self.peer.id})
        elif kind == "ping":
            await self._heartbeat()
        else:
            raise ProtocolError("unknown kind")

    async def _join(self, path: str, language: str) -> None:
        room = protocol.room_for(path, language)
        self.room = room
        await self.store.add(room_set(room.digest), self.peer.id)
        self.on_stage = await self.store.add(stage_set(room.digest), self.peer.id, cap=protocol.MAX_STAGE)
        await self.channel_layer.group_add(room.group, self.channel_name)
        await self.channel_layer.group_add(protocol.SITE_GROUP, self.channel_name)
        await self.send_json({"t": "hello", **self.peer.public()})
        await self._broadcast_counts(room)

    async def _move(self, position: dict[str, Any]) -> None:
        room = self.room
        if room is None:  # a move before the join: nobody to tell
            return
        if not self.on_stage:
            # A full page: try for a freed cursor slot now and then, never on every move.
            now = time.monotonic()
            if now - self.stage_tried < protocol.STAGE_RETRY:
                return
            self.stage_tried = now
            self.on_stage = await self.store.add(stage_set(room.digest), self.peer.id, cap=protocol.MAX_STAGE)
            if not self.on_stage:
                return
            await self._send_room_count(room)
        await self.channel_layer.group_send(room.group, {"type": "peer.move", **self.peer.public(), **position})

    async def _heartbeat(self) -> None:
        room = self.room
        if room is None:
            return
        await self.store.add(self.address, self.peer.id)
        await self.store.add(site_set(), self.peer.id)
        await self.store.add(room_set(room.digest), self.peer.id)
        if self.on_stage:
            await self.store.add(stage_set(room.digest), self.peer.id)
        # The reply carries fresh counts and the live cursor ids, so ghosts of a crashed worker
        # disappear here even though nobody announced them gone.
        await self.send_json(await self._room_message(room))
        await self.send_json({"t": "site", "site": await self.store.size(site_set())})

    # --- Counts --------------------------------------------------------------------------------

    async def _room_message(self, room: Room) -> dict[str, Any]:
        here = await self.store.size(room_set(room.digest))
        ids = await self.store.members(stage_set(room.digest), protocol.MAX_STAGE)
        return {"t": "room", "here": here, "ids": ids}

    async def _send_room_count(self, room: Room) -> None:
        await self.channel_layer.group_send(room.group, {"type": "presence.room", **await self._room_message(room)})

    async def _broadcast_counts(self, room: Room) -> None:
        await self._send_room_count(room)
        site = await self.store.size(site_set())
        await self.channel_layer.group_send(protocol.SITE_GROUP, {"type": "presence.site", "site": site})

    # --- Group events --------------------------------------------------------------------------

    async def peer_move(self, event: dict[str, Any]) -> None:
        if event["id"] != self.peer.id:
            await self.send_json({"t": "move", **{key: event[key] for key in ("id", "bus", "name", "a", "x", "y")}})

    async def peer_hide(self, event: dict[str, Any]) -> None:
        if event["id"] != self.peer.id:
            await self.send_json({"t": "hide", "id": event["id"]})

    async def peer_left(self, event: dict[str, Any]) -> None:
        if event["id"] != self.peer.id:
            await self.send_json({"t": "left", "id": event["id"]})

    async def presence_room(self, event: dict[str, Any]) -> None:
        await self.send_json({"t": "room", "here": event["here"], "ids": event["ids"]})

    async def presence_site(self, event: dict[str, Any]) -> None:
        await self.send_json({"t": "site", "site": event["site"]})

    # --- Housekeeping --------------------------------------------------------------------------

    async def _watch(self) -> None:
        """Hang up on a connection that never joins or goes silent (no heartbeat)."""
        while True:
            await asyncio.sleep(WATCH_EVERY)
            now = time.monotonic()
            if self.room is None and now - self.opened > protocol.JOIN_TIMEOUT:
                break
            if now - self.heard > protocol.IDLE_TIMEOUT:
                break
        self.watchdog = None
        await self._close(protocol.CLOSE_TIMEOUT)

    async def _close(self, code: int) -> None:
        if not self.closing:
            self.closing = True
            await self.close(code=code)
