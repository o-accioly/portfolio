"""Right to erasure: when a visitor withdraws consent, their reading rows go in the same request."""

from __future__ import annotations

from apps.consent.signals import consent_withdrawn

from .models import PageView


def erase_visitor(visitor_id: str = "", **kwargs) -> int:
    if not visitor_id:
        return 0
    deleted, _ = PageView.objects.filter(visitor_id=visitor_id).delete()
    return deleted


def connect() -> None:
    consent_withdrawn.connect(erase_visitor, dispatch_uid="analytics-erase-visitor")
