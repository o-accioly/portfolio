"""System roles renamed to English (the console's language): names and descriptions only.

Grants and ranks stay as they are. The values are frozen here, not read from `permissions.py`, so
this migration means the same thing whatever the catalog becomes later.
"""

from django.db import migrations

ENGLISH = {
    "owner": ("Owner", "Everything, including team, roles and the audit log."),
    "editor": ("Editor", "Looks after content and screens and publishes; does not delete or touch the team."),
    "reviewer": ("Reviewer", "Reads everything to review it; changes nothing, exports nothing, does not see the team."),
    "analyst": ("Analyst", "Audience and consent records only, read-only."),
}
PORTUGUESE = {
    "owner": ("Dono", "Tudo, inclusive equipe, papéis e auditoria."),
    "editor": ("Editor", "Cuida do conteúdo e das telas e publica; não apaga nem mexe na equipe."),
    "reviewer": ("Revisor", "Lê tudo para revisar; não muda nada, não exporta e não vê a equipe."),
    "analyst": ("Analista", "Só a audiência e os consentimentos, para leitura."),
}


def _rename(apps, names):
    Role = apps.get_model("backstage", "Role")
    for slug, (name, description) in names.items():
        Role.objects.filter(slug=slug, is_system=True).update(name=name, description=description)


def forward(apps, schema_editor):
    _rename(apps, ENGLISH)


def backward(apps, schema_editor):
    _rename(apps, PORTUGUESE)


class Migration(migrations.Migration):
    dependencies = [("backstage", "0003_english_labels")]

    operations = [migrations.RunPython(forward, backward)]
