"""Publish the four Kaya home tours while preserving local edits and uploaded demo media."""

from django.db import migrations

from apps.core.seed import read, translated
from apps.projects.seed import FILE
from apps.skills.seed import FILE as SKILLS_FILE

# Only add the new relationships. Editors can remove an older skill or layer in the backstage.
NEW_SKILLS = {
    "kayadoc": ("alpine", "tailwind", "channels", "whatsapp", "ai_agents"),
    "kayamind": ("postgresql", "redis", "celery", "htmx", "alpine", "tailwind"),
    "kaya-board": ("htmx", "alpine", "tailwind", "ai_agents"),
    "kayaeducation": ("celery", "alpine"),
}
NEW_LAYERS = {
    "kayadoc": ("runtime", "ai"),
    "kayamind": ("interface", "runtime"),
    "kaya-board": ("integrations", "ai"),
    "kayaeducation": ("runtime", "integrations"),
}
OLD_NAMES = {"kayadoc": "KayaDoc", "kayaeducation": "KayaEducation"}
FORMER_HOMES = {"kaya-board": "panorama", "kayaeducation": "aluno"}
OLD_EDUCATION_RUNS = {
    "en": "Live at kayaeducation.com.br, behind a login. It runs in Docker on Linux.",
    "pt-br": "No ar em kayaeducation.com.br, com acesso por login. Roda em Docker sobre Linux.",
    "es": "En línea en kayaeducation.com.br, con acceso por inicio de sesión. Corre en Docker sobre Linux.",
}
OLD_HOME = {"en": "Home page", "pt-br": "Página inicial", "es": "Página inicial"}
OLD_DOC_CAPTIONS = {
    "funcionalidades": {"en": "Features", "pt-br": "Funcionalidades", "es": "Funcionalidades"},
    "planos": {"en": "Plans", "pt-br": "Planos", "es": "Planes"},
}
OLD_LANDING = {
    "en": "Scrolling the public landing page",
    "pt-br": "Rolando a landing pública",
    "es": "Recorriendo la landing pública",
}

OLD_TAGLINES = {
    "kayadoc": {
        "en": "Doctors, patients and brands on the same platform, with payments and digital signatures.",
        "pt-br": "Médicos, pacientes e marcas na mesma plataforma, com pagamento e assinatura digital.",
        "es": "Médicos, pacientes y marcas en la misma plataforma, con pagos y firma digital.",
    },
    "kayamind": {
        "en": "The company where I've been responsible for product development since 2022.",
        "pt-br": "A empresa onde respondo pelo desenvolvimento dos produtos desde 2022.",
        "es": "La empresa donde estoy a cargo del desarrollo de los productos desde 2022.",
    },
    "kaya-board": {
        "en": "Interactive dashboards on Brazil's medical cannabis market, with individual access "
        "for each person at the client brand.",
        "pt-br": "Painéis interativos sobre o mercado de cannabis medicinal no Brasil, com acesso "
        "individual para cada pessoa da marca cliente.",
        "es": "Paneles interactivos sobre el mercado de cannabis medicinal en Brasil, con acceso "
        "individual para cada persona de la marca cliente.",
    },
    "kayaeducation": {
        "en": "A course platform with learning paths and a dedicated environment for each brand.",
        "pt-br": "Plataforma de cursos com trilhas de aprendizagem e um ambiente próprio para cada marca.",
        "es": "Plataforma de cursos con rutas de aprendizaje y un entorno propio para cada marca.",
    },
}


def replace_seed_text(queryset, field, previous, current):
    """Leave a translation set alone if someone edited it in the backstage."""
    old = translated({field: previous}, field)
    queryset.filter(**old).update(**translated({field: current}, field))


def refresh_product_names(queryset, field, current):
    previous = {
        lang: text.replace("Kaya Doc", "KayaDoc").replace("Kaya Education", "KayaEducation")
        for lang, text in current.items()
    }
    if previous != current:
        replace_seed_text(queryset, field, previous, current)


def move_demo_cover(screens, former, position, public_caption, demo_caption):
    home = screens.filter(section="monitor", key="home")
    if not home.exists():
        return
    if screens.filter(section="monitor", key=former).exists():
        # A new install already has both seeded rows. Current captions alone cannot identify a
        # public capture: an earlier import may have changed the text without replacing its file.
        if home.filter(
            assets__isnull=True, jobs__isnull=True, **translated({"caption": public_caption}, "caption")
        ).exists():
            return
        # A backstage editor already uses the destination. Keep it, and move the entire previous
        # cover to a free key with all of its captions, uploads and pending jobs still attached.
        taken = set(screens.filter(section="monitor").values_list("key", flat=True))
        suffix = 1
        while f"{former}-{suffix}" in taken:
            suffix += 1
        former = f"{former}-{suffix}"
    replace_seed_text(home, "caption", public_caption, demo_caption)
    home.update(key=former, position=position)


def refresh_screens(Screen, project, row):
    screens = Screen.objects.filter(project=project)
    former = FORMER_HOMES.get(row["slug"])
    previous_captions = {"home": OLD_HOME, "landing": OLD_LANDING}
    if row["slug"] == "kayadoc":
        previous_captions.update(OLD_DOC_CAPTIONS)
    relevant = set(previous_captions)
    positions = {(s["section"], s["key"]): i for i, s in enumerate(row["screens"])}
    if former and ("monitor", former) in positions:
        relevant.add(former)
        public_home = row["screens"][positions["monitor", "home"]]
        position = positions["monitor", former]
        move_demo_cover(screens, former, position, public_home["caption"], row["screens"][position]["caption"])

    for position, screen in enumerate(row["screens"]):
        if screen["key"] not in relevant:
            continue
        obj, created = screens.get_or_create(
            project=project,
            section=screen["section"],
            key=screen["key"],
            defaults={"position": position, **translated(screen, "caption")},
        )
        if not created and screen["key"] in previous_captions:
            old_caption = previous_captions[screen["key"]]
            replace_seed_text(screens.filter(pk=obj.pk), "caption", old_caption, screen["caption"])


def forwards(apps, schema_editor):
    Project = apps.get_model("projects", "Project")
    Screen = apps.get_model("projects", "ProjectScreen")
    Layer = apps.get_model("projects", "ProjectLayer")
    LayerKind = apps.get_model("projects", "LayerKind")
    Skill = apps.get_model("skills", "Skill")
    original_easypanel = Skill.objects.filter(
        key="easypanel",
        group__key="infra",
        position=3,
        is_build_tool=False,
        **translated({"name": dict.fromkeys(("en", "pt-br", "es"), "Easypanel")}, "name"),
    )
    for row in read(FILE)["projects"]:
        slug = row["slug"]
        if slug not in NEW_SKILLS:
            continue
        projects = Project.objects.filter(slug=slug)
        project = projects.first()
        if project is None:
            continue
        if slug in OLD_NAMES:
            projects.filter(name=OLD_NAMES[slug]).update(name=row["name"])
        replace_seed_text(projects, "tagline", OLD_TAGLINES[slug], row["tagline"])
        project.skills.add(*Skill.objects.filter(key__in=(*NEW_SKILLS[slug], "dokploy")))
        if slug in ("kayadoc", "kaya-board"):
            project.skills.remove(*original_easypanel)
            old_runs = {lang: value.replace("Dokploy", "Easypanel") for lang, value in row["runs"].items()}
            replace_seed_text(projects, "runs", old_runs, row["runs"])
        if slug == "kayamind":
            refresh_product_names(projects, "built", row["built"])
            for highlight in row["highlights"]:
                refresh_product_names(project.highlights.all(), "text", highlight)
        if slug == "kayaeducation":
            replace_seed_text(projects, "runs", OLD_EDUCATION_RUNS, row["runs"])
        for position, layer in enumerate(row["layers"]):
            if slug == "kayamind" and layer["kind"] == "app":
                refresh_product_names(Layer.objects.filter(project=project, kind__key="app"), "parts", layer["parts"])
            if layer["kind"] == "infra":
                current = layer["parts"]
                if slug == "kayaeducation":
                    previous = {lang: parts.removesuffix("\nDokploy") for lang, parts in current.items()}
                else:
                    previous = {lang: parts.replace("Dokploy", "Easypanel") for lang, parts in current.items()}
                replace_seed_text(Layer.objects.filter(project=project, kind__key="infra"), "parts", previous, current)
            if layer["kind"] in NEW_LAYERS[slug]:
                Layer.objects.get_or_create(
                    project=project,
                    kind=LayerKind.objects.get(key=layer["kind"]),
                    defaults={"position": position, **translated(layer, "parts", "note")},
                )
        refresh_screens(Screen, project, row)

    # A custom skill or one still used on another project belongs to the editor.
    original_easypanel.filter(projects__isnull=True).delete()
    Group = apps.get_model("skills", "SkillGroup")
    infra = next(group for group in read(SKILLS_FILE)["skill_groups"] if group["key"] == "infra")
    previous = {lang: text.replace("(Dokploy)", "(Dokploy, Easypanel)") for lang, text in infra["why"].items()}
    replace_seed_text(Group.objects.filter(key="infra"), "why", previous, infra["why"])


class Migration(migrations.Migration):
    dependencies = [("projects", "0007_seed_screens_round_two")]

    # A new upload may now belong to the public home. Replaying this move after a no-op
    # reversal would misclassify it as an older demo capture.
    operations = [migrations.RunPython(forwards)]
