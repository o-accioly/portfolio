"""Seed of the author: `profile.json` (the profile row and the career lanes)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from apps.core.seed import GetModel, translated, values

FILE = Path(__file__).with_name("profile.json")
PROFILE_FIELDS = (
    "name",
    "alias",
    "locality",
    "country",
    "school",
    "career_start_year",
    "linkedin_url",
    "github_url",
    "brand_name",
    "company_legal_name",
    "company_cnpj",
    "company_city",
)


def load(get_model: GetModel, data: dict[str, Any]) -> None:
    Profile = get_model("Profile")
    CareerTrack = get_model("CareerTrack")
    SkillGroup = get_model("skills.SkillGroup")
    profile = {field: data["profile"][field] for field in PROFILE_FIELDS}
    Profile.objects.update_or_create(pk=1, defaults={**profile, **translated(data["profile"], "headline")})
    groups = {group.key: group for group in SkillGroup.objects.all()}
    for row in data["tracks"]:
        CareerTrack.objects.update_or_create(
            key=row["key"],
            defaults={
                "name": row["name"],
                "start": date.fromisoformat(row["start"]),
                "end": date.fromisoformat(row["end"]) if row["end"] else None,
                "group": groups[row["group"]],
                "position": row["position"],
                **translated(row, "role"),
            },
        )


def export(get_model: GetModel) -> dict[str, Any]:
    Profile = get_model("Profile")
    CareerTrack = get_model("CareerTrack")
    profile = Profile.objects.get(pk=1)
    return {
        "profile": {**{field: getattr(profile, field) for field in PROFILE_FIELDS}, **values(profile, "headline")},
        "tracks": [
            {
                "key": t.key,
                "name": t.name,
                "start": t.start.isoformat(),
                "end": t.end.isoformat() if t.end else None,
                "group": t.group.key,
                "position": t.position,
                **values(t, "role"),
            }
            for t in CareerTrack.objects.select_related("group").order_by("position")
        ],
    }
