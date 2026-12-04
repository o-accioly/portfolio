"""Read side of the technologies: groups, the technology × product matrix and the services."""

from __future__ import annotations

from typing import Any

from django.utils.translation import get_language

from apps.core.cache import cached
from apps.site.content import get_content

from .models import Skill, SkillGroup


def skill_groups() -> list[dict[str, Any]]:
    def build():
        return [
            {
                "key": group.key,
                "label": group.name,
                "title": group.service_title,
                "body": group.service_body,
                "why": group.why,
                "skills": [skill.name for skill in group.skills.all()],
            }
            for group in SkillGroup.objects.prefetch_related("skills")
        ]

    return cached("groups", build)


def skill_count() -> int:
    return cached("skill-count", Skill.objects.count, language="all")


def matrix(projects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Technologies × products, one block per bus."""

    def build():
        total = len(projects)
        used_in = get_content(get_language())["skills"]["used_in"]
        out = []
        for group in SkillGroup.objects.prefetch_related("skills"):
            rows = []
            for skill in group.skills.all():
                cells = [{"slug": p["slug"], "name": p["name"], "on": skill.key in p["skill_keys"]} for p in projects]
                count = sum(cell["on"] for cell in cells)
                rows.append(
                    {
                        "id": skill.key,
                        "label": skill.name,
                        "cells": cells,
                        "count": count,
                        "uses": " ".join(cell["slug"] for cell in cells if cell["on"]),
                        "summary": used_in.format(count=count, total=total),
                        "names": ", ".join(cell["name"] for cell in cells if cell["on"]),
                    }
                )
            out.append({"bus": group.key, "label": group.name, "rows": rows})
        return out

    return cached("matrix", build)


def services(projects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per bus: what the author does there and the products where it already runs."""
    rows = []
    for group in skill_groups():
        weight = {
            p["slug"]: sum(1 for key in p["product_skill_keys"] if group_of(key) == group["key"]) for p in projects
        }
        ranked = sorted((p for p in projects if weight[p["slug"]]), key=lambda p: -weight[p["slug"]])
        rows.append({**group, "bus": group["key"], "projects": ranked[:4]})
    return rows


def group_of(skill_key: str) -> str:
    return skill_groups_by_key().get(skill_key, "")


def skill_groups_by_key() -> dict[str, str]:
    return cached(
        "skill-groups-by-key",
        lambda: dict(Skill.objects.values_list("key", "group__key")),
        language="all",
    )
