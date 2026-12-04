"""Abstract building blocks shared by every app's models."""

from __future__ import annotations

from django.core.validators import RegexValidator
from django.db import models


class TimeStampedModel(models.Model):
    """When a row was created and last changed. Feeds `lastmod` and cache invalidation."""

    created_at = models.DateTimeField("created at", auto_now_add=True)
    updated_at = models.DateTimeField("updated at", auto_now=True)

    class Meta:
        abstract = True


class OrderedModel(models.Model):
    """A hand-picked position, editable inline in the admin list."""

    position = models.PositiveSmallIntegerField("position", default=0, db_index=True)

    class Meta:
        abstract = True
        ordering = ("position", "pk")


class SingletonModel(models.Model):
    """A table that always holds exactly one row (pk=1), loaded with `get_solo()`."""

    singleton_id = 1

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        self.pk = self.singleton_id
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):  # the single row is edited, never removed
        return (0, {})

    @classmethod
    def get_solo(cls):
        obj, _ = cls._default_manager.get_or_create(pk=cls.singleton_id)
        return obj


KEY_VALIDATOR = RegexValidator(r"^[a-z0-9_-]+$", "Use lowercase letters, digits, - or _.")


def lines(text: str) -> list[str]:
    """A text field holding one item per line, as a list without blanks."""
    return [line.strip() for line in (text or "").splitlines() if line.strip()]
