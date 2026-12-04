"""Who is connected, shared by every worker process, forgotten on its own.

Every set is a sorted set of connection ids scored by last-seen time. A member that stops sending
heartbeats (a crashed worker, a laptop lid closed mid-page) is pruned after MEMBER_TTL, and a key
nobody writes to expires after KEY_TTL, so nothing outlives the visit by more than a few minutes.

Redis keys (database 3, beside the channel layer, so flushing the page cache never touches them):

    presence:site               every connection on the site
    presence:room:<digest>      connections on one page
    presence:stage:<digest>     the at most MAX_STAGE connections whose cursors are relayed
    presence:addr:<hmac>        connections from one address (keyed hash, never the address)

Tests run on the in-memory channel layer, which lives in one process; so does `MemoryStore`.
"""

from __future__ import annotations

import asyncio
import time
from abc import ABC, abstractmethod
from typing import Any

from django.conf import settings

from . import protocol

UNLIMITED = 10**9

# Atomic "add unless full": prune ghosts, refuse a newcomer when the set is at `cap`, else add or
# refresh, and keep the key alive. Returns the size, or -1 when refused.
ADD_SCRIPT = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[2])
local present = redis.call('ZSCORE', KEYS[1], ARGV[3])
if (not present) and redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[4]) then
  return -1
end
redis.call('ZADD', KEYS[1], ARGV[1], ARGV[3])
redis.call('EXPIRE', KEYS[1], ARGV[5])
return redis.call('ZCARD', KEYS[1])
"""


def site_set() -> str:
    return "presence:site"


def room_set(digest: str) -> str:
    return f"presence:room:{digest}"


def stage_set(digest: str) -> str:
    return f"presence:stage:{digest}"


def address_set(digest: str) -> str:
    return f"presence:addr:{digest}"


class Store(ABC):
    """Sorted sets with expiry. Every method prunes members older than MEMBER_TTL first."""

    @abstractmethod
    async def add(self, key: str, member: str, cap: int = UNLIMITED) -> bool:
        """Add or refresh `member`; refuse a new one when the set already holds `cap`."""

    @abstractmethod
    async def discard(self, key: str, member: str) -> None: ...

    @abstractmethod
    async def size(self, key: str) -> int: ...

    @abstractmethod
    async def members(self, key: str, limit: int) -> list[str]: ...


class MemoryStore(Store):
    """One process, one dict: for tests and the in-memory channel layer."""

    def __init__(self) -> None:
        self.sets: dict[str, dict[str, float]] = {}

    def _live(self, key: str) -> dict[str, float]:
        cutoff = time.time() - protocol.MEMBER_TTL
        live = {member: seen for member, seen in self.sets.get(key, {}).items() if seen > cutoff}
        if live:
            self.sets[key] = live
        else:
            self.sets.pop(key, None)
        return live

    async def add(self, key: str, member: str, cap: int = UNLIMITED) -> bool:
        live = self._live(key)
        if member not in live and len(live) >= cap:
            return False
        self.sets.setdefault(key, {})[member] = time.time()
        return True

    async def discard(self, key: str, member: str) -> None:
        self.sets.get(key, {}).pop(member, None)

    async def size(self, key: str) -> int:
        return len(self._live(key))

    async def members(self, key: str, limit: int) -> list[str]:
        live = self._live(key)
        return sorted(live, key=live.__getitem__)[:limit]


class RedisStore(Store):
    """Shared by every worker. One asyncio client per event loop (one per worker process)."""

    def __init__(self, url: str) -> None:
        self.url = url
        self._clients: dict[int, tuple[Any, Any]] = {}

    def _connection(self) -> tuple[Any, Any]:
        """The client and the registered add script for the running loop."""
        loop = id(asyncio.get_running_loop())
        if loop not in self._clients:
            from redis.asyncio import from_url

            client = from_url(self.url, socket_timeout=2, socket_connect_timeout=2)
            self._clients[loop] = (client, client.register_script(ADD_SCRIPT))
        return self._clients[loop]

    def _client(self) -> Any:
        return self._connection()[0]

    async def add(self, key: str, member: str, cap: int = UNLIMITED) -> bool:
        _, script = self._connection()
        now = time.time()
        args = [now, now - protocol.MEMBER_TTL, member, cap, protocol.KEY_TTL]
        return int(await script(keys=[key], args=args)) >= 0

    async def discard(self, key: str, member: str) -> None:
        await self._client().zrem(key, member)

    async def size(self, key: str) -> int:
        client = self._client()
        async with client.pipeline(transaction=True) as pipe:
            pipe.zremrangebyscore(key, "-inf", time.time() - protocol.MEMBER_TTL)
            pipe.zcard(key)
            _, size = await pipe.execute()
        return int(size)

    async def members(self, key: str, limit: int) -> list[str]:
        client = self._client()
        async with client.pipeline(transaction=True) as pipe:
            pipe.zremrangebyscore(key, "-inf", time.time() - protocol.MEMBER_TTL)
            pipe.zrange(key, 0, limit - 1)
            _, members = await pipe.execute()
        return [member.decode() for member in members]


_store: Store | None = None


def get_store() -> Store:
    """Redis when the channel layer is Redis (several processes); memory when it is in-memory."""
    global _store  # one store per process
    if _store is None:
        backend = str(settings.CHANNEL_LAYERS["default"]["BACKEND"])
        if backend.endswith("InMemoryChannelLayer"):
            _store = MemoryStore()
        else:
            url = getattr(settings, "PRESENCE_REDIS_URL", f"{settings.REDIS_URL}/3")
            _store = RedisStore(url)
    return _store


def reset_store() -> None:
    """Tests: start each case with nobody connected."""
    global _store
    _store = None
