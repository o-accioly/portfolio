"""Write side of consent: hash the IP, rate-limit, record the choice.

`decide()` is the only way a `ConsentRecord` is written. When a choice turns measurement off after
it was on (whatever button was pressed), it is recorded as a withdrawal and `consent_withdrawn` is
sent with the old visitor id, so the analytics app erases that visitor's rows in the same request.
"""

from __future__ import annotations

import hashlib
import hmac
import time

from django.conf import settings
from django.http import HttpRequest

from apps.core.cache import count_hit
from apps.core.http import client_ip

from . import state
from .models import USER_AGENT_LENGTH, ConsentRecord
from .signals import consent_withdrawn


def hash_ip(ip: str) -> str:
    """Keyed SHA-256 of the IP: the same IP gives the same hash (proof, rate limits), but the
    hash cannot be reversed without the SECRET_KEY."""
    if not ip:
        return ""
    return hmac.new(settings.SECRET_KEY.encode(), ip.encode(), hashlib.sha256).hexdigest()


def rate_limited(scope: str, key: str, limit: int, window: int) -> bool:
    """Fixed-window counter in the default cache (Redis in production: `incr` is atomic).

    Returns True once `limit` hits have been seen for `key` in the current `window` seconds."""
    bucket = int(time.time() // window)
    hits = count_hit(f"ratelimit:{scope}:{key}:{bucket}", window + 1)
    return bool(hits) and hits > limit  # None: the cache is down, fail open


def decide(request: HttpRequest, *, choice: str, analytics: bool) -> state.Choice:
    """Record the visitor's `choice` ("accept", "reject" or "custom"); the caller sets the cookie
    with `state.write`."""
    previous = state.read(request)  # even an expired one: its visitor id may hold rows
    if choice == "accept":
        analytics = True
    elif choice == "reject":
        analytics = False
    had_analytics = bool(previous and previous.measures)

    action = choice
    if had_analytics and not analytics:
        action = ConsentRecord.Action.WITHDRAW

    visitor_id = ""
    if analytics:
        # Keep the id across a renewed acceptance; a new one after a withdrawal (rotation).
        visitor_id = previous.visitor_id if had_analytics and previous else state.new_id()

    decided = state.Choice(
        anon_id=previous.anon_id if previous else state.new_id(),
        version=settings.CONSENT_POLICY_VERSION,
        timestamp=int(time.time()),
        analytics=analytics,
        visitor_id=visitor_id,
    )
    ConsentRecord.objects.create(
        anon_id=decided.anon_id,
        action=action,
        categories=decided.categories,
        policy_version=decided.version,
        ip_hash=hash_ip(client_ip(request)),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:USER_AGENT_LENGTH],
    )
    if had_analytics and not analytics and previous:
        consent_withdrawn.send(sender=ConsentRecord, visitor_id=previous.visitor_id)
    request._consent_choice = decided  # type: ignore[attr-defined]  # per-request memo (`state.current`)
    return decided
