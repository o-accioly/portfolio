"""Load the versioned content seeds into the database, or export the database back into them.

manage.py content_seed            # reload every app's JSON (idempotent)
manage.py content_seed --export   # write admin/backstage edits to the JSON files, ready to commit
"""

from __future__ import annotations

from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.core import seed
from apps.core.cache import bump_version


class Command(BaseCommand):
    help = "Load or export the content seed files (skills, profile, projects)."

    def add_arguments(self, parser):
        parser.add_argument("--export", action="store_true", help="Write the database to the seed files.")

    def handle(self, *args, export: bool = False, **options):
        for label in seed.SEED_APPS:
            module = seed.module(label)
            get = seed.getter(label, apps.get_model)
            if export:
                seed.write(module.FILE, module.export(get))
                self.stdout.write(f"exported {module.FILE.relative_to(module.FILE.parents[3])}")
            else:
                with transaction.atomic():
                    module.load(get, seed.read(module.FILE))
                self.stdout.write(f"loaded {label}")
        if not export:
            bump_version()
        self.stdout.write(self.style.SUCCESS("Done."))
