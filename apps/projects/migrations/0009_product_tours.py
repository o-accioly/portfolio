"""Extend existing projects without resetting backstage edits, uploads or publication choices."""

from itertools import product
from string import ascii_uppercase

from django.db import migrations

from apps.core.seed import getter, read, translated
from apps.projects.seed import FILE, load_projects
from apps.skills.seed import FILE as SKILLS_FILE

FEATURED = (
    "diapasao",
    "kayadoc",
    "kayaeducation",
    "kayamind",
    "kaya-board",
    "desbravador",
    "standup",
    "duetto",
    "explorando-gramado",
)
NEW_PROJECTS = ("kaya-flash", "trx-energia")
NEW_LAYERS = {
    "diapasao": ("runtime", "scheduling"),
    "kayadoc": ("scheduling",),
    "kayaeducation": ("realtime",),
    "kayamind": ("media",),
    "kaya-board": ("runtime",),
    "desbravador": ("realtime",),
    "standup": ("media",),
    "duetto": ("runtime",),
    "explorando-gramado": ("data",),
    "zipzap": ("runtime",),
    "sabo": ("realtime",),
    "optimum": ("runtime",),
}
NEW_SCREENS = {
    "diapasao": ("locacao", "prospeccao"),
    "kayadoc": ("agenda", "indicadores"),
    "kayaeducation": ("sala-ao-vivo",),
    "kayamind": ("receita-3d",),
    "kaya-board": ("sabo",),
    "standup": ("reuniao", "transcricao"),
}
NEW_SKILLS = {"kayamind": "threejs", "kayaeducation": "livekit", "standup": "livekit"}


def forwards(apps, schema_editor):
    get = getter("projects", apps.get_model)
    Project, Kind, Skill = get("Project"), get("LayerKind"), get("skills.Skill")
    data = read(FILE)
    rows = {row["slug"]: row for row in data["projects"]}
    groups = get("skills.SkillGroup").objects.in_bulk(field_name="key")
    for entry in read(SKILLS_FILE)["skills"]:
        if entry["key"] in NEW_SKILLS.values() and entry["group"] in groups:
            group = groups[entry["group"]]
            Skill.objects.get_or_create(
                key=entry["key"],
                defaults={"group": group, "position": entry["position"], **translated(entry, "name")},
            )
    for kind in data["layer_kinds"]:
        Kind.objects.get_or_create(key=kind["key"], defaults={"position": kind["position"], **translated(kind, "name")})
    kinds = Kind.objects.in_bulk(field_name="key")
    skills = Skill.objects.in_bulk(field_name="key")
    projects = Project.objects.in_bulk(field_name="slug")
    used_codes = {p.code for p in projects.values()}
    for slug in NEW_PROJECTS:
        if slug in projects or slug not in rows:
            continue
        row = rows[slug].copy()
        if row["code"] in used_codes:
            row["code"] = next(code for a, b in product(ascii_uppercase, repeat=2) if (code := a + b) not in used_codes)
        row["skills"] = [key for key in row["skills"] if key in skills]
        load_projects(get, [row], kinds)
        used_codes.add(row["code"])

    for slug, project in projects.items():
        if slug not in rows or (slug not in NEW_LAYERS and slug not in NEW_SCREENS):
            continue
        row = rows[slug]
        for index, layer in enumerate(row["layers"]):
            if layer["kind"] in NEW_LAYERS.get(slug, ()):
                project.layers.get_or_create(
                    kind=kinds[layer["kind"]], defaults={"position": index, **translated(layer, "parts", "note")}
                )
        for index, screen in enumerate(row["screens"]):
            if screen["key"] in NEW_SCREENS.get(slug, ()):
                project.screens.get_or_create(
                    section=screen["section"],
                    key=screen["key"],
                    defaults={"position": index, **translated(screen, "caption")},
                )
        if NEW_SKILLS.get(slug) in skills:
            project.skills.add(skills[NEW_SKILLS[slug]])

    # Keep any custom projects and the relative order of the remainder.
    priority = {slug: i for i, slug in enumerate((*FEATURED, *NEW_PROJECTS))}
    ordered = sorted(Project.objects.order_by("position", "pk"), key=lambda p: priority.get(p.slug, len(priority)))
    for position, project in enumerate(ordered):
        project.position = position
    Project.objects.bulk_update(ordered, ["position"])


class Migration(migrations.Migration):
    dependencies = [("projects", "0008_kaya_showcase")]
    operations = [migrations.RunPython(forwards)]
