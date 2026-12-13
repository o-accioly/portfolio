"""Give the recipe player its own project while retaining editorial changes and uploads."""

from itertools import product
from string import ascii_uppercase

from django.db import migrations
from django.db.models import Max

from apps.core.seed import getter, read, translated
from apps.projects.seed import FILE, load_projects


def forwards(apps, schema_editor):
    get = getter("projects", apps.get_model)
    Project = get("Project")
    seed = read(FILE)
    rows = seed["projects"]
    row = next((r.copy() for r in rows if r["slug"] == "kaya-receitas"), None)
    if row is None:
        return
    mind = Project.objects.filter(slug="kayamind").first()
    recipes = Project.objects.filter(slug=row["slug"]).first()
    if recipes is not None:
        # Fresh installations already loaded this case through 0002. Do not silently bind the
        # bundled gallery to an unrelated editorial project that happened to use this slug.
        required = {(s["section"], s["key"]) for s in row["screens"]}
        if not required.issubset(set(recipes.screens.values_list("section", "key"))):
            raise RuntimeError("Resolve the existing kaya-receitas project slug before applying this migration.")
    else:
        codes = set(Project.objects.values_list("code", flat=True))
        if row["code"] in codes:
            row["code"] = next(a + b for a, b in product(ascii_uppercase, repeat=2) if a + b not in codes)
        last = Project.objects.aggregate(last=Max("position"))["last"]
        row["position"] = last + 1 if last is not None else 0
        if mind:
            row["is_published"] = mind.is_published
            # Move the existing screens after creation, including their caption, job and asset FKs.
            sections = set(mind.screens.filter(key="receita-3d").values_list("section", flat=True))
            row["screens"] = [s for s in row["screens"] if s["key"] != "receita-3d" or s["section"] not in sections]
        row["skills"] = list(get("skills.Skill").objects.filter(key__in=row["skills"]).values_list("key", flat=True))
        Kind = get("LayerKind")
        needed = {layer["kind"] for layer in row["layers"]}
        for kind in seed["layer_kinds"]:
            if kind["key"] in needed:
                Kind.objects.get_or_create(
                    key=kind["key"], defaults={"position": kind["position"], **translated(kind, "name")}
                )
        load_projects(get, [row], Kind.objects.in_bulk(field_name="key"))
        recipes = Project.objects.get(slug=row["slug"])
        if mind:
            mind.screens.filter(key="receita-3d").update(project=recipes)
    if mind:
        # Only retire the stock recipe layer. A locally rewritten architecture is editorial content.
        media = next((layer for layer in row["layers"] if layer["kind"] == "media"), None)
        if media:
            mind.layers.filter(kind__key="media", **translated(media, "parts", "note")).delete()
        if not mind.layers.filter(kind__key="media").exists():
            mind.skills.remove(*get("skills.Skill").objects.filter(key="threejs"))


class Migration(migrations.Migration):
    dependencies = [("projects", "0009_product_tours")]
    operations = [migrations.RunPython(forwards)]
