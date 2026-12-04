"""Write side of the projects shared by the backstage and the Django admin."""

from __future__ import annotations

from collections.abc import Iterable

from django.db import transaction
from django.http import HttpRequest

from apps.core.audit import request_audit

from .models import Project


def set_published(projects: Iterable[Project], publish: bool, request: HttpRequest | None) -> list[Project]:
    """Take `projects` live or offline; returns those whose state changed, each with its audit entry.

    Rows are locked and saved one by one (not `update()`), so the cache-version signal fires and a
    concurrent toggle cannot record a change that did not happen.
    """
    changed: list[Project] = []
    action = "project.publish" if publish else "project.unpublish"
    with transaction.atomic():
        for project in Project.objects.select_for_update().filter(pk__in=[p.pk for p in projects]).order_by("pk"):
            if project.is_published == publish:
                continue
            project.is_published = publish
            project.save(update_fields=["is_published", "updated_at"])
            request_audit(request, action, project, changes={"is_published": [not publish, publish]})
            changed.append(project)
    return changed
