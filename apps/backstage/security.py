"""Sign-in hardening: throttling, the second factor, recovery codes and the idle clock.

**Throttling** lives in the `security` cache (Redis, errors *not* ignored, so an outage closes the
door instead of opening it). Failures are counted per username + hashed IP (`BACKSTAGE_LOGIN_ATTEMPTS`
in `BACKSTAGE_LOCKOUT_SECONDS`), and also per IP alone and per username alone with wider limits, so
spraying many names from one address, or one name from many spoofed addresses, is slowed down too.
The username is hashed before it becomes a key.

**TOTP** (RFC 6238 via `pyotp`): the secret is `base32(HMAC-SHA256(SECRET_KEY, "backstage-totp:" + seed))`
and only the seed is stored. A code is accepted once (`last_step`), within one 30 s step of drift.
Rotating the `SECRET_KEY` therefore resets every authenticator: members sign in with a recovery code
or an owner resets their 2FA.

**Recovery codes**: eight per enrolment, 10 characters from an unambiguous alphabet (about 50 bits
each), stored as keyed SHA-256 (a slow hash adds nothing at that entropy) and consumed atomically.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from contextlib import suppress
from dataclasses import dataclass

import pyotp
import segno
from django.conf import settings
from django.core.cache import caches
from django.db import transaction
from django.utils import timezone
from django.utils.safestring import SafeString, mark_safe

from .models import RecoveryCode, TotpDevice

ISSUER = "oAccioly Faz · Backstage"
STEP_SECONDS = 30
RECOVERY_COUNT = 8
RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
#: Wider limits that catch spraying (one IP, many names) and spoofed addresses (one name, many IPs).
IP_ATTEMPTS = 30
USERNAME_ATTEMPTS = 50
#: Wrong second-factor codes accepted before the half-signed-in session is thrown away.
CODE_ATTEMPTS = 5


class ThrottleUnavailable(Exception):
    """The throttle store did not answer: refuse the attempt instead of allowing it unchecked."""


def _key(scope: str, value: str) -> str:
    digest = hmac.new(settings.SECRET_KEY.encode(), f"{scope}:{value}".encode(), hashlib.sha256).hexdigest()
    return f"backstage:throttle:{scope}:{digest[:40]}"


def _limits(username: str, ip_hash: str) -> list[tuple[str, int]]:
    name = username.strip().lower()
    return [
        (_key("pair", f"{name}|{ip_hash}"), settings.BACKSTAGE_LOGIN_ATTEMPTS),
        (_key("ip", ip_hash), IP_ATTEMPTS),
        (_key("user", name), USERNAME_ATTEMPTS),
    ]


def login_locked(username: str, ip_hash: str) -> bool:
    store = caches["security"]
    try:
        counts = store.get_many([key for key, _ in _limits(username, ip_hash)])
    except Exception as error:  # the store is down: fail closed
        raise ThrottleUnavailable from error
    return any(int(counts.get(key) or 0) >= limit for key, limit in _limits(username, ip_hash))


def login_failed(username: str, ip_hash: str) -> bool:
    """Count a failure; True when this failure is the one that locks the username + IP pair."""
    store = caches["security"]
    window = settings.BACKSTAGE_LOCKOUT_SECONDS
    locked_now = False
    try:
        for index, (key, limit) in enumerate(_limits(username, ip_hash)):
            if store.add(key, 1, timeout=window):
                hits = 1
            else:
                try:
                    hits = store.incr(key)
                except ValueError:  # expired between add and incr
                    store.set(key, 1, timeout=window)
                    hits = 1
            if index == 0 and hits == limit:
                locked_now = True
    except Exception as error:
        raise ThrottleUnavailable from error
    return locked_now


def login_succeeded(username: str, ip_hash: str) -> None:
    """A good password clears the pair's counter (not the wider ones)."""
    with suppress(Exception):  # clearing a counter is best effort
        caches["security"].delete(_limits(username, ip_hash)[0][0])


def code_attempt(user_pk: int) -> int:
    """Count a wrong second-factor code for this user; returns how many in the window."""
    store = caches["security"]
    key = _key("code", str(user_pk))
    try:
        if store.add(key, 1, timeout=settings.BACKSTAGE_LOCKOUT_SECONDS):
            return 1
        return int(store.incr(key))
    except ValueError:
        store.set(key, 1, timeout=settings.BACKSTAGE_LOCKOUT_SECONDS)
        return 1
    except Exception as error:
        raise ThrottleUnavailable from error


def code_attempts(user_pk: int) -> int:
    try:
        return int(caches["security"].get(_key("code", str(user_pk))) or 0)
    except Exception as error:
        raise ThrottleUnavailable from error


# ---- TOTP ---------------------------------------------------------------------------------------


def new_seed() -> str:
    return secrets.token_hex(32)


def secret_from_seed(seed: str) -> str:
    raw = hmac.new(settings.SECRET_KEY.encode(), f"backstage-totp:{seed}".encode(), hashlib.sha256).digest()
    return base64.b32encode(raw[:20]).decode("ascii")


def provisioning_uri(seed: str, username: str) -> str:
    return pyotp.TOTP(secret_from_seed(seed)).provisioning_uri(name=username, issuer_name=ISSUER)


def qr_svg(uri: str) -> SafeString:
    """The enrolment QR as inline SVG (no image request, nothing external)."""
    svg = segno.make(uri, error="m").svg_inline(scale=5, border=2, dark="#0e1a22", light="#ffffff")
    # Generated by segno from our own otpauth URI: only <svg>/<path> markup, no user-supplied text.
    return mark_safe(svg)  # noqa: S308  # nosec B308 B703


def grouped(secret: str) -> str:
    """The secret in groups of four, for typing it by hand."""
    return " ".join(secret[i : i + 4] for i in range(0, len(secret), 4))


def _normalise(code: str) -> str:
    return "".join(ch for ch in (code or "") if ch.isdigit())


def matching_step(seed: str, code: str, after_step: int = 0, now: float | None = None) -> int | None:
    """The time step `code` belongs to (current one, or one step either side), if newer than `after_step`."""
    digits = _normalise(code)
    if len(digits) != 6:
        return None
    totp = pyotp.TOTP(secret_from_seed(seed))
    current = int((now if now is not None else time.time()) // STEP_SECONDS)
    for step in (current - 1, current, current + 1):
        if step > after_step and hmac.compare_digest(totp.at(step * STEP_SECONDS), digits):
            return step
    return None


def verify_device(device: TotpDevice, code: str) -> bool:
    """Check `code` against the device and burn its step, atomically (a code works once)."""
    with transaction.atomic():
        locked = TotpDevice.objects.select_for_update().get(pk=device.pk)
        step = matching_step(locked.seed, code, after_step=locked.last_step)
        if step is None:
            return False
        locked.last_step = step
        locked.save(update_fields=["last_step"])
    return True


# ---- recovery codes -----------------------------------------------------------------------------


def _code_hash(code: str) -> str:
    clean = "".join(ch for ch in (code or "").lower() if ch in RECOVERY_ALPHABET)
    return hmac.new(settings.SECRET_KEY.encode(), f"backstage-recovery:{clean}".encode(), hashlib.sha256).hexdigest()


def new_recovery_codes(user) -> list[str]:
    """Replace the user's recovery codes with eight fresh ones; returns them in clear, once."""
    codes = []
    for _ in range(RECOVERY_COUNT):
        raw = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    with transaction.atomic():
        RecoveryCode.objects.filter(user=user).delete()
        RecoveryCode.objects.bulk_create([RecoveryCode(user=user, code_hash=_code_hash(code)) for code in codes])
    return codes


def use_recovery_code(user, code: str) -> bool:
    """Consume one unused code of `user`; a single UPDATE, so two requests can't both use it."""
    if len("".join(ch for ch in (code or "") if ch.isalnum())) != 10:
        return False
    used = RecoveryCode.objects.filter(user=user, code_hash=_code_hash(code), used_at__isnull=True).update(
        used_at=timezone.now()
    )
    return used == 1


def recovery_left(user) -> int:
    return RecoveryCode.objects.filter(user=user, used_at__isnull=True).count()


@dataclass(frozen=True)
class Enrolment:
    seed: str
    uri: str
    secret: str
