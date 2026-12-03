"""The audit trail: one writer (`record_audit`) and one vocabulary (`ACTIONS`).

Every backstage write records exactly one entry inside the transaction of the write, so a rolled
back change leaves no entry and a committed one always has its entry. An entry keeps who (the user
and their username at that moment), what (`ACTIONS`), on what (type, id, a short label), the
`{field: [before, after]}` diff with secrets masked, and where from: a keyed hash of the IP (never
the IP), a truncated User-Agent and a per-request id.

A test sweeps the code for `record_audit(..., "<action>")` calls and fails on any action missing
from `ACTIONS` or any action in `ACTIONS` that nothing records.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import models
from django.http import HttpRequest

from apps.consent.services import client_ip

from .models import AuditLog

ACTIONS: dict[str, str] = {
    "auth.login": "Entrou",
    "auth.logout": "Saiu",
    "auth.locked": "Acesso bloqueado por tentativas",
    "auth.2fa_enabled": "Ativou a verificação em duas etapas",
    "auth.2fa_failed": "Errou o código de verificação",
    "auth.recovery_used": "Entrou com um código de recuperação",
    "auth.recovery_renewed": "Gerou novos códigos de recuperação",
    "auth.password_changed": "Trocou a senha",
    "project.add": "Criou projeto",
    "project.edit": "Editou projeto",
    "project.publish": "Publicou projeto",
    "project.unpublish": "Tirou projeto do ar",
    "project.delete": "Apagou projeto",
    "screen.add": "Criou tela",
    "screen.edit": "Editou tela",
    "screen.reorder": "Reordenou telas",
    "screen.delete": "Apagou tela",
    "media.upload": "Enviou arquivo",
    "media.delete": "Removeu arquivo",
    "skill.edit": "Editou tecnologia",
    "skillgroup.edit": "Editou barramento",
    "profile.edit": "Editou perfil",
    "legal.edit": "Editou documento legal",
    "legal.publish": "Publicou documento legal",
    "consent.export": "Exportou consentimentos",
    "member.add": "Adicionou membro",
    "member.edit": "Editou membro",
    "member.deactivate": "Desativou membro",
    "member.reset_2fa": "Zerou a verificação em duas etapas",
    "role.add": "Criou papel",
    "role.edit": "Editou papel",
    "role.delete": "Apagou papel",
}

#: Field names whose values never reach an entry, in any form.
SECRET_MARKERS = ("password", "secret", "token", "seed", "otp", "code_hash", "recovery")
MASK = "••••"
USER_AGENT_LENGTH = 160
REPR_LENGTH = 200


def hash_ip(ip: str) -> str:
    """Keyed SHA-256 of the IP, with a context of its own (the consent records use another)."""
    if not ip:
        return ""
    return hmac.new(settings.SECRET_KEY.encode(), f"backstage-ip:{ip}".encode(), hashlib.sha256).hexdigest()


def request_id(request: HttpRequest | None) -> str:
    """A random id for this request, shared by every entry it writes."""
    if request is None:
        return ""
    value = getattr(request, "_backstage_request_id", None)
    if value is None:
        value = secrets.token_hex(8)
        request._backstage_request_id = value  # type: ignore[attr-defined]
    return value


def _plain(value: Any) -> Any:
    """A JSON-safe copy of a field value."""
    if isinstance(value, models.Model):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        items = [_plain(v) for v in value]
        return sorted(items, key=str) if isinstance(value, set | frozenset) else items
    if value is None or isinstance(value, bool | int | float | str):
        return value if not isinstance(value, str) or len(value) <= 2000 else value[:2000] + "…"
    return str(value)


def is_secret(field: str) -> bool:
    name = field.lower()
    return any(marker in name for marker in SECRET_MARKERS)


def mask(changes: Mapping[str, Any]) -> dict[str, Any]:
    """`changes` with every secret-looking field replaced by a mask, values made JSON-safe."""
    clean: dict[str, Any] = {}
    for field, pair in changes.items():
        if is_secret(field):
            clean[field] = [MASK, MASK]
        else:
            clean[field] = _plain(pair)
    return clean


def snapshot(instance: models.Model, fields: Iterable[str]) -> dict[str, Any]:
    """Current values of `fields` (many-to-many as sorted labels)."""
    data: dict[str, Any] = {}
    for name in fields:
        field = instance._meta.get_field(name)
        if field.many_to_many:
            data[name] = sorted(str(obj) for obj in getattr(instance, name).all()) if instance.pk else []
        else:
            data[name] = _plain(getattr(instance, field.attname if field.is_relation else name))
    return data


def diff(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, list[Any]]:
    """`{field: [before, after]}` for every field whose value changed."""
    keys = list(dict.fromkeys([*before, *after]))
    return {key: [before.get(key), after.get(key)] for key in keys if before.get(key) != after.get(key)}


def record_audit(
    request: HttpRequest | None,
    action: str,
    target: models.Model | None = None,
    *,
    changes: Mapping[str, Any] | None = None,
    actor: Any = None,
    target_repr: str = "",
) -> AuditLog:
    """Append one entry. `action` must be in `ACTIONS`; the caller runs this inside its transaction."""
    if action not in ACTIONS:
        raise ValueError(f"Unknown audit action: {action}")
    user = actor
    if user is None and request is not None:
        user = getattr(request, "user", None)
    if user is not None and not getattr(user, "is_authenticated", False):
        user = None
    meta = request.META if request is not None else {}
    return AuditLog.objects.create(
        actor=user,
        actor_label=(user.get_username() if user is not None else "")[:150],
        action=action,
        target_type=target._meta.label_lower if target is not None else "",
        target_id=str(target.pk) if target is not None and target.pk is not None else "",
        target_repr=(target_repr or (str(target) if target is not None else ""))[:REPR_LENGTH],
        changes=mask(changes or {}),
        ip_hash=hash_ip(client_ip(request)) if request is not None else "",
        user_agent=str(meta.get("HTTP_USER_AGENT", ""))[:USER_AGENT_LENGTH],
        request_id=request_id(request),
    )
