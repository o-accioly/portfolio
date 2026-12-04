"""The audit trail as the domain apps see it: they announce a write, the back office records it.

Domain apps must not import the back office, so they call `request_audit` and `apps.backstage`
(which owns the trail) records the entry. Receivers run synchronously, inside the caller's
transaction, so a rolled-back write leaves no entry and an unknown action raises as a direct call
would.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from django.db import models
from django.dispatch import Signal
from django.http import HttpRequest

#: Sent with `request`, `action`, `target`, `changes` and `actor`.
audit_requested = Signal()


def request_audit(
    request: HttpRequest | None,
    action: str,
    target: models.Model,
    *,
    changes: Mapping[str, Any],
    actor: Any = None,
) -> None:
    audit_requested.send(
        sender=type(target), request=request, action=action, target=target, changes=changes, actor=actor
    )
