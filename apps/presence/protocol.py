"""The live-cursor wire protocol: limits, identities, rooms and message validation.

Client to server (JSON objects, `t` is the kind):

    {"t": "join", "path": "/pt-br/projects/x/", "lang": "pt-br"}   first message, exactly once
    {"t": "move", "a": "projects", "x": 0.42, "y": 0.13}            pointer inside anchor `a`
    {"t": "leave"}                                                  pointer left the window
    {"t": "ping"}                                                   heartbeat, every ~15 s

`a` is the id (or `data-presence-anchor`) of the page section under the pointer, or "" for the
whole document; `x` and `y` are fractions of that element's box. A section keeps its content
between a 1440 px and a 390 px layout, so a cursor over a project title on a desktop still lands
on that title on a phone, where document fractions would drift by whole screens.

Server to client:

    {"t": "hello", "id", "bus", "name"}                  who you are on this connection
    {"t": "room", "here": n, "ids": [...]}               people on this page, cursors on stage
    {"t": "site", "site": n}                             people on the whole site
    {"t": "move", "id", "bus", "name", "a", "x", "y"}    a peer's pointer
    {"t": "hide", "id"}                                  a peer's pointer left their window
    {"t": "left", "id"}                                  a peer closed the page
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import secrets
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.urls import Resolver404, resolve
from django.utils import translation

# --- Limits ----------------------------------------------------------------------------------

MAX_MESSAGE_CHARS = 256  # the biggest valid message is about 90 characters
RATE_PER_SECOND = 30  # token bucket: sustained rate and burst, per connection
MAX_PER_IP = 10  # open connections from one address (tabs, a shared office NAT)
MAX_STAGE = 20  # cursors relayed per page; everyone else is still counted
MAX_SITE = 5000  # connections on the whole site
MEMBER_TTL = 40  # seconds without a heartbeat before a member is a ghost (client pings every 15 s)
KEY_TTL = 180  # seconds an untouched Redis key lives
JOIN_TIMEOUT = 10  # seconds to send `join` after connecting
IDLE_TIMEOUT = 45  # seconds without any message before the server hangs up
STAGE_RETRY = 3  # seconds between attempts to win a cursor slot on a full page

# Close codes the client reads to choose its back-off.
CLOSE_MALFORMED = 4400
CLOSE_TIMEOUT = 4408
CLOSE_TOO_BIG = 4413
CLOSE_TOO_MANY = 4429

# The six bus cap colours of the console, and anonymous instrument names (translated client-side).
BUSES = ("lang", "data", "ui", "ai", "infra", "integ")
INSTRUMENTS = (
    "bass",
    "guitar",
    "sax",
    "drums",
    "piano",
    "trumpet",
    "violin",
    "flute",
    "electric",
    "cello",
    "keys",
    "pandeiro",
)
# Pages only; the admin and machine files never get a room.
PAGE_NAMESPACES = {"home", "projects", "legal"}

PATH_RE = re.compile(r"^/[A-Za-z0-9/_.\-]{0,199}$")
ANCHOR_RE = re.compile(r"^(?:[A-Za-z][A-Za-z0-9_\-]{0,47})?$")
POSITION_DIGITS = 4


class ProtocolError(ValueError):
    """The client sent something no honest client sends: the connection is closed."""


class TooBigError(ProtocolError):
    """The frame is over MAX_MESSAGE_CHARS."""


@dataclass(frozen=True)
class Peer:
    id: str
    bus: str
    name: str

    @classmethod
    def new(cls) -> Peer:
        return cls(
            id=secrets.token_hex(4),
            bus=BUSES[secrets.randbelow(len(BUSES))],
            name=INSTRUMENTS[secrets.randbelow(len(INSTRUMENTS))],
        )

    def public(self) -> dict[str, str]:
        return {"id": self.id, "bus": self.bus, "name": self.name}


@dataclass(frozen=True)
class Room:
    key: str  # "projects:detail|slug=x"
    digest: str  # short hash, safe as a group name and a Redis key

    @property
    def group(self) -> str:
        return f"presence.room.{self.digest}"

    @classmethod
    def named(cls, key: str) -> Room:
        return cls(key=key, digest=hashlib.blake2b(key.encode(), digest_size=8).hexdigest())


SITE_GROUP = "presence.site"
ELSEWHERE = "elsewhere"  # 404 pages and anything that is not a page


def room_for(path: str, language: str) -> Room:
    """The page a path shows, by route name and arguments: language and query string never count."""
    try:
        with translation.override(language):
            match = resolve(path)
    except Resolver404:
        return Room.named(ELSEWHERE)
    if match.namespace not in PAGE_NAMESPACES or not match.url_name:
        return Room.named(ELSEWHERE)
    arguments = [str(value) for value in match.args]
    arguments += [f"{name}={value}" for name, value in sorted(match.kwargs.items())]
    return Room.named(f"{match.namespace}:{match.url_name}|{'&'.join(arguments)}")


def address_key(scope: dict[str, Any]) -> str:
    """A keyed hash of the visitor's address, for the per-address limit. The address itself is
    never stored, logged or sent anywhere."""
    headers = dict(scope.get("headers") or [])
    address = headers.get(b"cf-connecting-ip", b"").decode("latin-1").strip()
    if not address:
        client = scope.get("client") or ("unknown", 0)
        address = str(client[0])
    digest = hmac.new(settings.SECRET_KEY.encode(), address.encode(), hashlib.sha256)
    return digest.hexdigest()[:24]


# --- Validation -------------------------------------------------------------------------------


def decode(text: str | None, data: bytes | None) -> dict[str, Any]:
    """Size-check and parse one frame. Raises ProtocolError (TooBigError for size) on anything odd."""
    if data is not None or text is None:
        raise ProtocolError("binary frame")
    if len(text) > MAX_MESSAGE_CHARS:
        raise TooBigError("message too large")
    try:
        content = json.loads(text, parse_constant=_reject_constant)
    except ValueError as error:
        raise ProtocolError("not JSON") from error
    if not isinstance(content, dict) or not isinstance(content.get("t"), str):
        raise ProtocolError("not a message")
    return content


def _reject_constant(name: str) -> None:
    raise ValueError(name)  # NaN, Infinity


def parse_join(content: dict[str, Any]) -> tuple[str, str]:
    path, language = content.get("path"), content.get("lang")
    if not isinstance(path, str) or not PATH_RE.match(path):
        raise ProtocolError("bad path")
    languages = {code for code, _ in settings.LANGUAGES}
    if not isinstance(language, str) or language.lower() not in languages:
        raise ProtocolError("bad language")
    return path, language.lower()


def parse_move(content: dict[str, Any]) -> dict[str, Any]:
    anchor = content.get("a", "")
    if not isinstance(anchor, str) or not ANCHOR_RE.match(anchor):
        raise ProtocolError("bad anchor")
    return {"a": anchor, "x": _fraction(content.get("x")), "y": _fraction(content.get("y"))}


def _fraction(value: Any) -> float:
    # bool is an int in Python; a coordinate is never true or false.
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ProtocolError("bad coordinate")
    return round(min(max(float(value), 0.0), 1.0), POSITION_DIGITS)
