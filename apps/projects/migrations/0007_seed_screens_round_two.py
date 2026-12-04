"""Reloads `seed/projects.json` after the second round of screen captures.

Screens changed (new pages and recordings, retired login pages, Optimum's documents page), so
existing databases get the same rows a fresh one does. The loader updates screens in place by
section and key, keeping any uploaded media attached to them.
"""

from django.db import migrations

from apps.core.seed import migration_loader


class Migration(migrations.Migration):
    dependencies = [("projects", "0006_video_renditions_and_jobs")]

    operations = [migrations.RunPython(migration_loader("projects"), migrations.RunPython.noop)]
