"""Loads `seed/legal.json`, so a fresh database already has the three legal documents."""

from django.db import migrations


def forwards(apps, schema_editor):
    from apps.legal.seed import load

    load(lambda name: apps.get_model("legal", name))


class Migration(migrations.Migration):
    dependencies = [("legal", "0001_initial")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
