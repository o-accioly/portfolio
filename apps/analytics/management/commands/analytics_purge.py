"""Delete reading rows older than `ANALYTICS_RETENTION_DAYS`; daily aggregates are kept."""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.analytics.models import PageView


class Command(BaseCommand):
    help = "Apaga leituras de página mais antigas que ANALYTICS_RETENTION_DAYS (os totais diários ficam)."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--dry-run", action="store_true", help="Só conta, sem apagar.")

    def handle(self, *args, **options) -> None:
        cutoff = timezone.now() - timedelta(days=settings.ANALYTICS_RETENTION_DAYS)
        old = PageView.objects.filter(created_at__lt=cutoff)
        if options["dry_run"]:
            self.stdout.write(f"{old.count()} leitura(s) anteriores a {cutoff:%Y-%m-%d} seriam apagadas.")
            return
        deleted, _ = old.delete()
        self.stdout.write(self.style.SUCCESS(f"{deleted} leitura(s) anteriores a {cutoff:%Y-%m-%d} apagadas."))
