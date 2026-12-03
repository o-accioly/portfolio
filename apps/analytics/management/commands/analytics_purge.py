"""Delete reading rows older than `ANALYTICS_RETENTION_DAYS`; daily aggregates are kept."""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.analytics.models import PageView


class Command(BaseCommand):
    help = "Delete page reads older than ANALYTICS_RETENTION_DAYS (daily totals are kept)."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--dry-run", action="store_true", help="Only count, without deleting.")

    def handle(self, *args, **options) -> None:
        cutoff = timezone.now() - timedelta(days=settings.ANALYTICS_RETENTION_DAYS)
        old = PageView.objects.filter(created_at__lt=cutoff)
        if options["dry_run"]:
            self.stdout.write(f"{old.count()} page read(s) before {cutoff:%Y-%m-%d} would be deleted.")
            return
        deleted, _ = old.delete()
        self.stdout.write(self.style.SUCCESS(f"{deleted} page read(s) before {cutoff:%Y-%m-%d} deleted."))
