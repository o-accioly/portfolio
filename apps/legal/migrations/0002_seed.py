"""Loads `seed/legal.json`, so a fresh database already has the three legal documents."""

from django.db import migrations

from apps.core.seed import migration_loader


class Migration(migrations.Migration):
    dependencies = [("legal", "0001_initial")]

    operations = [migrations.RunPython(migration_loader("legal"), migrations.RunPython.noop)]
