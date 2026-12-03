"""The backstage's own key ring: `BACKSTAGE_TOTP_KEYS`, apart from Django's `SECRET_KEY`.

Why a separate key: the authenticator secrets must survive a `DJANGO_SECRET_KEY` rotation (after a
leak, say), and a leaked `SECRET_KEY` alone must not open them.

- The setting is a list (comma separated in the environment). The **first** key is current: every
  new box is sealed with it. The others are old keys, still accepted for opening a box.
- A key is at least 43 characters (`secrets.token_urlsafe(32)`, 256 bits) and is never the
  `SECRET_KEY` itself; `checks.py` refuses anything else at startup.
- Each key is used through a derived AES-256 key (`HMAC-SHA256(key, "backstage-totp-wrap")`), so the
  raw value never touches the cipher, and a short fingerprint (`key_id`) names it inside each box.

A **box** is `v1.<key id>.<base64url(nonce ‖ AES-GCM ciphertext ‖ tag)>`, with a context string as
associated data (`backstage-totp:<user id>`): a box copied to another row does not open there.

This module imports nothing from the app's models, so settings files may import `DEV_TOTP_KEY`.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import os
from collections.abc import Iterable

from django.core.exceptions import ImproperlyConfigured

#: `secrets.token_urlsafe(32)` is 43 characters: 32 random bytes.
MIN_KEY_LENGTH = 43
#: A long key made of a handful of characters ("aaaa…", "abab…") is not random: refuse it.
MIN_DISTINCT_CHARACTERS = 16
#: Development and test settings only; the deploy check refuses it.
DEV_TOTP_KEY = "dev-only-backstage-totp-key-not-a-secret-0123456789"
VERSION = "v1"
NONCE_BYTES = 12


class KeyUnavailable(Exception):
    """The box was sealed with a key that is not configured any more, or it was tampered with."""


def key_problems(keys: Iterable[str], forbidden: Iterable[str] = ()) -> list[str]:
    """What is wrong with a key list, as messages that never quote a key."""
    values = [str(key) for key in keys]
    if not values:
        return ["BACKSTAGE_TOTP_KEYS is empty: set at least one key."]
    problems = []
    blocked = {str(value) for value in forbidden if value}
    for index, key in enumerate(values):
        position = "the current key" if index == 0 else f"old key #{index}"
        if len(key) < MIN_KEY_LENGTH:
            problems.append(f"BACKSTAGE_TOTP_KEYS: {position} is shorter than {MIN_KEY_LENGTH} characters.")
        elif len(set(key)) < MIN_DISTINCT_CHARACTERS:
            problems.append(f"BACKSTAGE_TOTP_KEYS: {position} is not random enough.")
        if "," in key or key != key.strip():
            problems.append(f"BACKSTAGE_TOTP_KEYS: {position} has a comma or surrounding spaces.")
        if key in blocked:
            problems.append(f"BACKSTAGE_TOTP_KEYS: {position} reuses SECRET_KEY; it must be a key of its own.")
    if len(set(values)) != len(values):
        problems.append("BACKSTAGE_TOTP_KEYS lists the same key twice.")
    return problems


def configured_keys() -> tuple[str, ...]:
    """The key ring from settings, current key first. Missing or empty: refuse to work."""
    from django.conf import settings

    raw = getattr(settings, "BACKSTAGE_TOTP_KEYS", None)
    if isinstance(raw, str):
        raw = raw.split(",")
    keys = tuple(str(key).strip() for key in raw or () if str(key).strip())
    if not keys:
        raise ImproperlyConfigured("BACKSTAGE_TOTP_KEYS is not set.")
    return keys


def key_id(key: str) -> str:
    """A short public fingerprint of a key: which key sealed a box, without revealing it."""
    return hmac.new(key.encode(), b"backstage-key-id", hashlib.sha256).hexdigest()[:8]


def _cipher(key: str):
    # Imported here: only the code paths that seal or open a box need the library.
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    return AESGCM(hmac.new(key.encode(), b"backstage-totp-wrap", hashlib.sha256).digest())


def wrap(plain: bytes, context: str) -> str:
    """Seal `plain` with the current key, bound to `context`."""
    current = configured_keys()[0]
    nonce = os.urandom(NONCE_BYTES)
    sealed = _cipher(current).encrypt(nonce, plain, context.encode())
    body = base64.urlsafe_b64encode(nonce + sealed).decode("ascii").rstrip("=")
    return f"{VERSION}.{key_id(current)}.{body}"


def unwrap(box: str, context: str) -> tuple[bytes, bool]:
    """`(plain, stale)`: the opened box, and whether it was sealed with an old key."""
    from cryptography.exceptions import InvalidTag

    try:
        version, kid, body = (box or "").split(".")
        data = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
    except (ValueError, binascii.Error):
        raise KeyUnavailable("Malformed box.") from None
    if version != VERSION or len(data) <= NONCE_BYTES:
        raise KeyUnavailable("Malformed box.")
    keys = configured_keys()
    for index, key in enumerate(keys):
        if not hmac.compare_digest(key_id(key), kid):
            continue
        try:
            plain = _cipher(key).decrypt(data[:NONCE_BYTES], data[NONCE_BYTES:], context.encode())
        except InvalidTag:
            raise KeyUnavailable("The box does not open with its key.") from None
        return plain, index != 0
    raise KeyUnavailable("The box was sealed with a key that is no longer configured.")


def is_current(box: str) -> bool:
    """Whether `box` names the current key (no decryption)."""
    parts = (box or "").split(".")
    return len(parts) == 3 and hmac.compare_digest(parts[1], key_id(configured_keys()[0]))
