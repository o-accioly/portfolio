"""Periods in whole local days, today included ("7 days" starts at midnight six days ago).

Shared by the admin's period filter, the backstage lists and the audience charts, so a "7 days" in
one place counts the same rows as in another.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from django.utils import timezone

#: Day counts a period filter offers.
DAYS = (1, 7, 30, 90)
#: `?period=` values and their labels.
CHOICES = tuple((str(days), "Today" if days == 1 else f"{days} days") for days in DAYS)


def start_day(days: int) -> date:
    """The first local date of the last `days` days."""
    return timezone.localdate() - timedelta(days=days - 1)


def since(days: int) -> datetime:
    """Local midnight at the start of the last `days` days."""
    return timezone.make_aware(datetime.combine(start_day(days), time.min))
