"""The second round of screen captures, applied to databases that already hold content.

Only screens change: each project's screens are created or updated from `seed/projects.json` (caption
and order), and the pages the new captures retired are removed, unless a file was uploaded for them in
the backstage. Projects, their publication state, highlights, facts and layers are left as they are, so
nothing edited in production is overwritten.
"""

from django.db import migrations

from apps.core.seed import read, translated

RETIRED = {
    ("kaya-board", "pacientes"),  # now the cover (home)
    ("kaya-board", "entrar"),
    ("kayaeducation", "entrar"),
    ("desbravador", "painel"),  # now the cover (home)
    ("optimum", "quem-somos"),  # replaced by "documentos"
}


# The seed used by 0002 follows the current release. These keys changed meaning in 0008.
# Let that migration move old covers with their assets and jobs before applying the new captions.
DEFER_TO_KAYA_SHOWCASE = {
    "kaya-board": {("monitor", "home"), ("monitor", "panorama"), ("inside", "landing")},
    "kayaeducation": {("monitor", "home"), ("monitor", "aluno"), ("inside", "landing")},
    "kayadoc": {("monitor", "home"), ("monitor", "funcionalidades"), ("monitor", "planos"), ("inside", "landing")},
    "kayamind": {("monitor", "home"), ("inside", "landing")},
}


def screens_forwards(apps, schema_editor):
    from apps.projects.seed import FILE

    Project = apps.get_model("projects", "Project")
    ProjectScreen = apps.get_model("projects", "ProjectScreen")
    for row in read(FILE)["projects"]:
        project = Project.objects.filter(slug=row["slug"]).first()
        if project is None:
            continue
        for position, screen in enumerate(row.get("screens", [])):
            if (screen["section"], screen["key"]) in DEFER_TO_KAYA_SHOWCASE.get(row["slug"], set()):
                continue
            ProjectScreen.objects.update_or_create(
                project=project,
                section=screen["section"],
                key=screen["key"],
                defaults={"position": position, **translated(screen, "caption")},
            )
    for slug, key in RETIRED:
        ProjectScreen.objects.filter(
            project__slug=slug, section="monitor", key=key, assets__isnull=True, jobs__isnull=True
        ).delete()


class Migration(migrations.Migration):
    dependencies = [("projects", "0006_video_renditions_and_jobs")]

    operations = [migrations.RunPython(screens_forwards, migrations.RunPython.noop)]
