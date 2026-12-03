"""Move the cookieless counters from Redis into `DailyStat`.

The middleware already does this at most once a minute; run it from a scheduler (or by hand
before reading the numbers) when the site is quiet.
"""

from django.core.management.base import BaseCommand

from apps.analytics import aggregates


class Command(BaseCommand):
    help = "Grava no banco as contagens agregadas de visitas que estão no Redis."

    def handle(self, *args, **options) -> None:
        moved = aggregates.flush()
        self.stdout.write(self.style.SUCCESS(f"{moved} visita(s) gravada(s) nas estatísticas diárias."))
