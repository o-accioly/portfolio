"""Loads `seed/profile.json`, so a fresh database already shows the whole site."""

from django.db import migrations

from apps.core.seed import migration_loader


class Migration(migrations.Migration):
    dependencies = [("profile", "0001_initial"), ("skills", "0002_seed")]

    operations = [migrations.RunPython(migration_loader("profile"), migrations.RunPython.noop)]
