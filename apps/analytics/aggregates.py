"""Cookieless daily counters: increment in Redis, flush to `DailyStat`.

Each counted page view runs one `HINCRBY` on a per-day hash whose field is the bucket (route,
language, referring host, device, bot flag): atomic, no read-modify-write, no database write on the
request path. `flush()` moves the counts into Postgres with an `INSERT ... ON CONFLICT DO UPDATE
SET views = views + n`. It renames each day's hash before reading it, so increments that arrive
during a flush land in a fresh hash and are never lost; a crash between the rename and the commit
leaves the renamed hash behind, and the next flush picks it up.

Without django-redis (the test settings use the local-memory cache) a process-local counter with a
lock stands in, so the same code path runs in tests.
"""

from __future__ import annotations

import logging
import secrets
import threading
from collections import Counter
from collections.abc import Iterable
from contextlib import suppress
from datetime import date

from django.core.cache import cache
from django.db import connection, transaction
from django.utils import timezone
from redis.exceptions import ResponseError

from .models import DailyStat

logger = logging.getLogger(__name__)

PREFIX = "site:analytics"
DAYS_KEY = f"{PREFIX}:days"
SEPARATOR = "\x1f"
KEEP_SECONDS = 60 * 60 * 24 * 40  # an unflushed day disappears after 40 days instead of growing forever
FLUSH_LOCK = "analytics:flush-lock"
FLUSH_EVERY = 60

Bucket = tuple[str, str, str, str, bool]


def _field(bucket: Bucket) -> str:
    route, language, referrer, device, bot = bucket
    return SEPARATOR.join((route, language, referrer, device, "1" if bot else "0"))


def _bucket(field: str) -> Bucket | None:
    parts = field.split(SEPARATOR)
    if len(parts) != 5:
        return None
    route, language, referrer, device, bot = parts
    return route, language, referrer, device, bot == "1"


def _redis():
    try:
        from django_redis import get_redis_connection

        return get_redis_connection("default")
    except NotImplementedError:  # the default cache is not django-redis
        return None


# ---- local fallback (tests, no Redis) ---------------------------------------------------

_memory: Counter[tuple[str, str]] = Counter()
_memory_lock = threading.Lock()


def _memory_drain() -> list[tuple[str, str, int]]:
    with _memory_lock:
        items = [(day, field, count) for (day, field), count in _memory.items()]
        _memory.clear()
    return items


# ---- public API -------------------------------------------------------------------------


def count(bucket: Bucket, day: date | None = None) -> None:
    day_key = (day or timezone.localdate()).isoformat()
    field = _field(bucket)
    client = _redis()
    if client is None:
        with _memory_lock:
            _memory[(day_key, field)] += 1
        return
    hash_key = f"{PREFIX}:day:{day_key}"
    pipe = client.pipeline(transaction=False)
    pipe.hincrby(hash_key, field, 1)
    pipe.expire(hash_key, KEEP_SECONDS)
    pipe.sadd(DAYS_KEY, day_key)
    pipe.execute()


def _redis_drain(client) -> Iterable[tuple[str, str, int, str]]:
    """Yield (day, field, count, staging key) from every pending hash, renaming each first."""
    today = timezone.localdate().isoformat()
    for raw_day in client.smembers(DAYS_KEY):
        day = raw_day.decode() if isinstance(raw_day, bytes) else raw_day
        source = f"{PREFIX}:day:{day}"
        staging = f"{PREFIX}:flush:{day}:{secrets.token_hex(4)}"
        if client.exists(source):
            with suppress(ResponseError):  # expired between the two calls
                client.rename(source, staging)
        elif day < today:  # no more increments come for a past day
            client.srem(DAYS_KEY, day)
    for raw_key in client.scan_iter(match=f"{PREFIX}:flush:*", count=100):
        key = raw_key.decode() if isinstance(raw_key, bytes) else raw_key
        day = key.split(":")[-2]
        for raw_field, raw_count in client.hgetall(key).items():
            field = raw_field.decode() if isinstance(raw_field, bytes) else raw_field
            yield day, field, int(raw_count), key


def _upsert(rows: list[tuple[str, Bucket, int]]) -> None:
    table = DailyStat._meta.db_table
    sql = (
        f"INSERT INTO {table} (day, route, language, referrer_host, device, is_bot, views) "  # noqa: S608  # nosec B608 - table name from the model
        "VALUES (%s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (day, route, language, referrer_host, device, is_bot) "
        f"DO UPDATE SET views = {table}.views + EXCLUDED.views"
    )
    params = [(day, *bucket, views) for day, bucket, views in rows]
    with connection.cursor() as cursor:
        cursor.executemany(sql, params)


def flush() -> int:
    """Move every pending count into `DailyStat`. Returns the number of page views moved."""
    client = _redis()
    staged: dict[str, list[tuple[str, Bucket, int]]] = {}
    if client is None:
        for day, field, views in _memory_drain():
            bucket = _bucket(field)
            if bucket:
                staged.setdefault("", []).append((day, bucket, views))
    else:
        for day, field, views, key in _redis_drain(client):
            bucket = _bucket(field)
            if bucket:
                staged.setdefault(key, []).append((day, bucket, views))
            else:
                staged.setdefault(key, [])
    moved = 0
    for key, rows in staged.items():
        with transaction.atomic():
            if rows:
                _upsert(rows)
        if client is not None and key:
            client.delete(key)
        moved += sum(views for _, _, views in rows)
    return moved


def maybe_flush() -> None:
    """Flush at most once a minute across all workers, so the table fills without a cron."""
    if cache.add(FLUSH_LOCK, 1, timeout=FLUSH_EVERY):
        try:
            flush()
        except Exception:  # a failed flush keeps the counts in Redis for the next one
            logger.exception("analytics flush failed")
