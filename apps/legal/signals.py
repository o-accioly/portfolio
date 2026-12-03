"""Any change to a legal document or section invalidates every cached legal page at once."""

from __future__ import annotations

from django.db.models.signals import post_delete, post_save

from .models import LegalDocument, LegalSection
from .selectors import bump_version


def _bump(**kwargs) -> None:
    bump_version()


def connect() -> None:
    for model in (LegalDocument, LegalSection):
        post_save.connect(_bump, sender=model, dispatch_uid=f"legal-bump-save-{model.__name__}")
        post_delete.connect(_bump, sender=model, dispatch_uid=f"legal-bump-delete-{model.__name__}")
