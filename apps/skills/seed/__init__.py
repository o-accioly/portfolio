"""Seed of the technologies: `skills.json` (bus groups and skills)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from apps.core.seed import GetModel, translated, values

FILE = Path(__file__).with_name("skills.json")


def load(get_model: GetModel, data: dict[str, Any]) -> None:
    SkillGroup = get_model("SkillGroup")
    Skill = get_model("Skill")
    groups = {}
    for row in data["skill_groups"]:
        groups[row["key"]], _ = SkillGroup.objects.update_or_create(
            key=row["key"],
            defaults={"position": row["position"], **translated(row, "name", "service_title", "service_body", "why")},
        )
    for row in data["skills"]:
        Skill.objects.update_or_create(
            key=row["key"],
            defaults={
                "group": groups[row["group"]],
                "position": row["position"],
                "is_build_tool": row["is_build_tool"],
                **translated(row, "name"),
            },
        )


def export(get_model: GetModel) -> dict[str, Any]:
    SkillGroup = get_model("SkillGroup")
    Skill = get_model("Skill")
    return {
        "skill_groups": [
            {"key": g.key, "position": g.position, **values(g, "name", "service_title", "service_body", "why")}
            for g in SkillGroup.objects.order_by("position")
        ],
        "skills": [
            {
                "key": s.key,
                "group": s.group.key,
                "position": s.position,
                "is_build_tool": s.is_build_tool,
                **values(s, "name"),
            }
            for s in Skill.objects.select_related("group").order_by("group__position", "position")
        ],
    }
