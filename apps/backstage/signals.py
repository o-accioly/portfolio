"""Receivers of the backstage, connected in `BackstageConfig.ready()`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from django.db import models
from django.http import HttpRequest

from apps.core.audit import audit_requested

from .audit import record_audit


def record_requested_audit(
    sender: type[models.Model],
    *,
    request: HttpRequest | None,
    action: str,
    target: models.Model,
    changes: Mapping[str, Any],
    actor: Any,
    **kwargs: Any,
) -> None:
    """A write made outside the backstage (the Django admin, the video worker) joins the same trail."""
    record_audit(request, action, target, changes=changes, actor=actor)


def connect() -> None:
    audit_requested.connect(record_requested_audit, dispatch_uid="backstage-record-requested-audit")
