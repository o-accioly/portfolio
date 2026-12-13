"""Seed of the projects: `projects.json` (system layer kinds and every project with its children)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from apps.core.seed import GetModel, translated, values

FILE = Path(__file__).with_name("projects.json")
TEXT_FIELDS = ("kind", "tagline", "role", "problem", "built", "runs", "illustration")
PLAIN_FIELDS = ("code", "name", "since", "url", "repo", "host", "demo_screens", "position")


def load(get_model: GetModel, data: dict[str, Any]) -> None:
    LayerKind = get_model("LayerKind")
    kinds = {}
    for row in data["layer_kinds"]:
        kinds[row["key"]], _ = LayerKind.objects.update_or_create(
            key=row["key"], defaults={"position": row["position"], **translated(row, "name")}
        )
    load_projects(get_model, data["projects"], kinds)


def load_projects(get_model: GetModel, rows: list[dict[str, Any]], kinds: dict[str, Any]) -> None:
    Project = get_model("Project")
    Skill = get_model("skills.Skill")
    skills = {skill.key: skill for skill in Skill.objects.all()}
    try:
        SlugRedirect = get_model("SlugRedirect")
    except LookupError:  # migration 0002 runs before the table exists; 0005 loads the redirects
        SlugRedirect = None
    for row in rows:
        previous = row.get("previous_slugs", [])
        # A renamed project: move the existing row to its new slug instead of creating a twin.
        if previous and not Project.objects.filter(slug=row["slug"]).exists():
            Project.objects.filter(slug__in=previous).update(slug=row["slug"])
        project, _ = Project.objects.update_or_create(
            slug=row["slug"],
            defaults={
                **{field: row[field] for field in PLAIN_FIELDS},
                "is_published": row.get("is_published", True),
                **translated(row, *TEXT_FIELDS),
            },
        )
        project.skills.set([skills[key] for key in row["skills"]])
        load_redirects(SlugRedirect, project, previous)
        # Highlights, facts and layers have no identity beyond their text: the file is the truth, so
        # they are rebuilt. Screens do have one (section + key) and carry uploaded media, so they are
        # updated in place and only the ones gone from the file are removed.
        project.highlights.all().delete()
        project.facts.all().delete()
        project.layers.all().delete()
        for position, text in enumerate(row["highlights"]):
            project.highlights.create(position=position, **translated({"text": text}, "text"))
        for position, fact in enumerate(row["facts"]):
            project.facts.create(position=position, **translated(fact, "label", "value"))
        for position, layer in enumerate(row["layers"]):
            project.layers.create(position=position, kind=kinds[layer["kind"]], **translated(layer, "parts", "note"))
        kept = []
        for position, screen in enumerate(row["screens"]):
            obj, _ = project.screens.update_or_create(
                section=screen["section"],
                key=screen["key"],
                defaults={"position": position, **translated(screen, "caption")},
            )
            kept.append(obj.pk)
        project.screens.exclude(pk__in=kept).delete()


def load_redirects(SlugRedirect: Any, project: Any, previous: list[str]) -> None:
    if SlugRedirect is None:
        return
    for old_slug in previous:
        SlugRedirect.objects.update_or_create(old_slug=old_slug, defaults={"project": project})


def export(get_model: GetModel) -> dict[str, Any]:
    LayerKind = get_model("LayerKind")
    Project = get_model("Project")
    projects = Project.objects.order_by("position").prefetch_related(
        "skills__group", "highlights", "facts", "layers__kind", "screens", "slug_redirects"
    )
    return {
        "layer_kinds": [
            {"key": k.key, "position": k.position, **values(k, "name")} for k in LayerKind.objects.order_by("position")
        ],
        "projects": [
            {
                "slug": p.slug,
                **{field: getattr(p, field) for field in PLAIN_FIELDS},
                "is_published": p.is_published,
                "previous_slugs": sorted(r.old_slug for r in p.slug_redirects.all()),
                "skills": [s.key for s in sorted(p.skills.all(), key=lambda s: (s.group.position, s.position))],
                **values(p, *TEXT_FIELDS),
                "highlights": [values(h, "text")["text"] for h in p.highlights.all()],
                "facts": [values(f, "label", "value") for f in p.facts.all()],
                "layers": [{"kind": layer.kind.key, **values(layer, "parts", "note")} for layer in p.layers.all()],
                "screens": [{"section": s.section, "key": s.key, **values(s, "caption")} for s in p.screens.all()],
            }
            for p in projects
        ],
    }
