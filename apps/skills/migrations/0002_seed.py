"""Loads `seed/skills.json`, so a fresh database already shows the whole site."""

from django.db import migrations

from apps.core.seed import migration_loader


class Migration(migrations.Migration):
    dependencies = [("skills", "0001_initial")]

    operations = [migrations.RunPython(migration_loader("skills"), migrations.RunPython.noop)]
