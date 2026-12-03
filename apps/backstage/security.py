"""Sign-in hardening: throttling, the second factor, recovery codes and the idle clock.

**Throttling** lives in the `security` cache (Redis, errors *not* ignored, so an outage closes the
door instead of opening it). Failures are counted per username + hashed IP (`BACKSTAGE_LOGIN_ATTEMPTS`
in `BACKSTAGE_LOCKOUT_SECONDS`), and also per IP alone and per username alone with wider limits, so
spraying many names from one address, or one name from many spoofed addresses, is slowed down too.
The username is hashed before it becomes a key. These keys live for minutes, so they stay keyed by
the `SECRET_KEY`: rotating it only resets the counters.

**TOTP** (RFC 6238 via `pyotp`): the secret is 20 random bytes, stored only sealed with the current
`BACKSTAGE_TOTP_KEYS` key (AES-GCM, bound to the user, see `keys.py`). A code is accepted once
(`last_step`), within one 30 s step of drift. A device sealed with an old key is re-sealed with the
current one on its next good code (or by `manage.py backstage_rewrap_totp`), so keys rotate without
anyone setting up their authenticator again, and the `SECRET_KEY` plays no part.

**Recovery codes**: eight per enrolment, 10 characters from an unambiguous alphabet (about 50 bits
each), stored as `HMAC-SHA256(<the member's TOTP secret>, code)` (a slow hash adds nothing at that
entropy) and consumed atomically. Keyed by the TOTP secret, they follow it: unaffected by any key
rotation, and gone with it when the second factor is reset.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import time
from contextlib import suppress

import pyotp
import segno
from django.conf import settings
from django.core.cache import caches
from django.db import transaction
from django.utils import timezone
from django.utils.safestring import SafeString, mark_safe

from . import keys
from .models import RecoveryCode, TotpDevice

logger = logging.getLogger(__name__)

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

SECRET_BYTES = 20


def new_secret() -> bytes:
    return secrets.token_bytes(SECRET_BYTES)


def _context(user_pk: int) -> str:
    return f"backstage-totp:{user_pk}"


def seal(user_pk: int, secret: bytes) -> str:
    """The secret sealed for `user_pk` with the current key: what the database (or session) keeps."""
    return keys.wrap(secret, _context(user_pk))


def open_box(user_pk: int, box: str) -> tuple[bytes, bool]:
    """`(secret, stale)`; raises `keys.KeyUnavailable` when no configured key opens it."""
    return keys.unwrap(box, _context(user_pk))


def create_device(user, secret: bytes, *, last_step: int = 0) -> TotpDevice:
    return TotpDevice.objects.create(
        user=user, wrapped_secret=seal(user.pk, secret), confirmed_at=timezone.now(), last_step=last_step
    )


def device_secret(device: TotpDevice) -> bytes:
    return open_box(device.user_id, device.wrapped_secret)[0]


def secret_b32(secret: bytes) -> str:
    return base64.b32encode(secret).decode("ascii")


def provisioning_uri(secret: bytes, username: str) -> str:
    return pyotp.TOTP(secret_b32(secret)).provisioning_uri(name=username, issuer_name=ISSUER)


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


def matching_step(secret: bytes, code: str, after_step: int = 0, now: float | None = None) -> int | None:
    """The time step `code` belongs to (current one, or one step either side), if newer than `after_step`."""
    digits = _normalise(code)
    if len(digits) != 6:
        return None
    totp = pyotp.TOTP(secret_b32(secret))
    current = int((now if now is not None else time.time()) // STEP_SECONDS)
    for step in (current - 1, current, current + 1):
        if step > after_step and hmac.compare_digest(totp.at(step * STEP_SECONDS), digits):
            return step
    return None


def verify_device(device: TotpDevice, code: str) -> bool:
    """Check `code` against the device and burn its step, atomically (a code works once).

    A device sealed with an old key is re-sealed with the current one in the same write.
    """
    with transaction.atomic():
        locked = TotpDevice.objects.select_for_update().get(pk=device.pk)
        try:
            secret, stale = open_box(locked.user_id, locked.wrapped_secret)
        except keys.KeyUnavailable:
            logger.warning("backstage: a TOTP device does not open with any configured key (user %s)", locked.user_id)
            return False
        step = matching_step(secret, code, after_step=locked.last_step)
        if step is None:
            return False
        locked.last_step = step
        fields = ["last_step"]
        if stale:
            locked.wrapped_secret = seal(locked.user_id, secret)
            fields.append("wrapped_secret")
        locked.save(update_fields=fields)
    return True


def rewrap_all() -> tuple[int, int]:
    """Re-seal every device sealed with an old key; `(re-sealed, unreadable)`."""
    done = unreadable = 0
    for pk in TotpDevice.objects.values_list("pk", flat=True):
        with transaction.atomic():
            device = TotpDevice.objects.select_for_update().get(pk=pk)
            if keys.is_current(device.wrapped_secret):
                continue
            try:
                secret, _ = open_box(device.user_id, device.wrapped_secret)
            except keys.KeyUnavailable:
                unreadable += 1
                continue
            device.wrapped_secret = seal(device.user_id, secret)
            device.save(update_fields=["wrapped_secret"])
            done += 1
    return done, unreadable


# ---- recovery codes -----------------------------------------------------------------------------


def _code_hash(secret: bytes, code: str) -> str:
    clean = "".join(ch for ch in (code or "").lower() if ch in RECOVERY_ALPHABET)
    return hmac.new(secret, f"backstage-recovery:{clean}".encode(), hashlib.sha256).hexdigest()


def new_recovery_codes(user) -> list[str]:
    """Replace the user's recovery codes with eight fresh ones; returns them in clear, once.

    The user must have a TOTP device: its secret keys the hashes.
    """
    secret = device_secret(TotpDevice.objects.get(user=user))
    codes = []
    for _ in range(RECOVERY_COUNT):
        raw = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    with transaction.atomic():
        RecoveryCode.objects.filter(user=user).delete()
        RecoveryCode.objects.bulk_create(
            [RecoveryCode(user=user, code_hash=_code_hash(secret, code)) for code in codes]
        )
    return codes


def use_recovery_code(user, code: str) -> bool:
    """Consume one unused code of `user`; a single UPDATE, so two requests can't both use it."""
    if len("".join(ch for ch in (code or "") if ch.isalnum())) != 10:
        return False
    device = TotpDevice.objects.filter(user=user).first()
    if device is None:
        return False
    try:
        secret = device_secret(device)
    except keys.KeyUnavailable:
        return False
    used = RecoveryCode.objects.filter(user=user, code_hash=_code_hash(secret, code), used_at__isnull=True).update(
        used_at=timezone.now()
    )
    return used == 1


def recovery_left(user) -> int:
    return RecoveryCode.objects.filter(user=user, used_at__isnull=True).count()
