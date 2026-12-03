"""Move the cookieless counters from Redis into `DailyStat`.

The middleware already does this at most once a minute; run it from a scheduler (or by hand
before reading the numbers) when the site is quiet.
"""

from django.core.management.base import BaseCommand

from apps.analytics import aggregates


class Command(BaseCommand):
    help = "Write the aggregated visit counts held in Redis to the database."

    def handle(self, *args, **options) -> None:
        moved = aggregates.flush()
        self.stdout.write(self.style.SUCCESS(f"{moved} visit(s) saved to the daily stats."))
