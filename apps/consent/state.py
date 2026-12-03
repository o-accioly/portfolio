"""The visitor's choice, as a signed first-party cookie.

The cookie holds the choice, the policy version it was made under, when it was made, the random
id that ties it to its `ConsentRecord`, and, only while measurement is on, the random visitor id
that `PageView` rows carry. It is signed with the SECRET_KEY: withdrawing consent deletes the rows
of the visitor id in the cookie, so a forged id must never be accepted. It is HttpOnly (scripts
learn the state from the banner's `data-*` attributes) and SameSite=Lax.

A choice is "current" while it was made under the live `CONSENT_POLICY_VERSION` and is younger
than `CONSENT_MAX_AGE_DAYS`; otherwise the banner asks again.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from django.conf import settings
from django.core import signing
from django.http import HttpRequest, HttpResponse

from .storage import CONSENT_COOKIE

SALT = "consent.choice"
CATEGORIES = ("necessary", "analytics")


def new_id() -> str:
    """A random 128-bit id as 32 hex characters: no clock, no host, nothing derivable."""
    return secrets.token_hex(16)


@dataclass(frozen=True)
class Choice:
    anon_id: str
    version: str
    timestamp: int
    analytics: bool
    visitor_id: str = ""

    @property
    def is_current(self) -> bool:
        age = time.time() - self.timestamp
        return self.version == settings.CONSENT_POLICY_VERSION and 0 <= age < max_age_seconds()

    @property
    def made_at(self) -> datetime:
        return datetime.fromtimestamp(self.timestamp, tz=UTC)

    @property
    def categories(self) -> dict[str, bool]:
        return {"necessary": True, "analytics": self.analytics}

    def with_analytics(self, analytics: bool) -> Choice:
        return replace(self, analytics=analytics)


def max_age_seconds() -> int:
    return settings.CONSENT_MAX_AGE_DAYS * 24 * 60 * 60


def read(request: HttpRequest) -> Choice | None:
    """The choice in the request's cookie, or None if absent, tampered with or malformed."""
    raw = request.COOKIES.get(CONSENT_COOKIE)
    if not raw:
        return None
    try:
        data = signing.loads(raw, salt=SALT)
        choice = Choice(
            anon_id=str(data["id"])[:32],
            version=str(data["v"])[:20],
            timestamp=int(data["t"]),
            analytics=bool(data["a"]),
            visitor_id=str(data.get("vid", ""))[:32] if data.get("a") else "",
        )
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        return None
    return choice


def current(request: HttpRequest) -> Choice | None:
    """The choice if it still holds (same policy version, not expired), else None. Cached on the
    request so the middleware, the context processor and the views read the cookie once."""
    if not hasattr(request, "_consent_choice"):
        choice = read(request)
        request._consent_choice = choice if choice and choice.is_current else None  # type: ignore[attr-defined]
    return request._consent_choice  # type: ignore[attr-defined]


def analytics_allowed(request: HttpRequest) -> bool:
    choice = current(request)
    return bool(choice and choice.analytics and choice.visitor_id)


def write(response: HttpResponse, choice: Choice, *, secure: bool) -> None:
    payload = {"id": choice.anon_id, "v": choice.version, "t": choice.timestamp, "a": int(choice.analytics)}
    if choice.analytics and choice.visitor_id:
        payload["vid"] = choice.visitor_id
    response.set_cookie(
        CONSENT_COOKIE,
        signing.dumps(payload, salt=SALT, compress=False),
        max_age=max_age_seconds(),
        path="/",
        secure=secure,
        httponly=True,
        samesite="Lax",
    )
