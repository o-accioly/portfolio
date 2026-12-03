"""First-party analytics in two layers.

`DailyStat`: cookieless aggregates for every visit, nothing personal. One row per day, route name,
language, referring host, device class and bot flag, holding a count. Counted in Redis and flushed
here (`aggregates.py`); kept for good.

`PageView`: one row per page read, only for visitors who accepted the "analytics" category. Carries
a random visitor id from the consent cookie, so it is pseudonymous personal data: deleted when the
visitor withdraws (`signals.py`) and after `ANALYTICS_RETENTION_DAYS` (`analytics_purge`).
"""

from __future__ import annotations

from django.db import models


class Device(models.TextChoices):
    DESKTOP = "desktop", "Desktop"
    TABLET = "tablet", "Tablet"
    MOBILE = "mobile", "Mobile"
    BOT = "bot", "Bot"


class DailyStat(models.Model):
    day = models.DateField("day")
    route = models.CharField("page", max_length=120, help_text="Route name, never the address with parameters.")
    language = models.CharField("language", max_length=8)
    referrer_host = models.CharField("source", max_length=100, help_text="Referring domain, 'direct' or 'internal'.")
    device = models.CharField("device", max_length=10, choices=Device.choices)
    is_bot = models.BooleanField("bot", default=False)
    views = models.PositiveIntegerField("visits", default=0)

    class Meta:
        verbose_name = "daily stat"
        verbose_name_plural = "daily stats"
        ordering = ("-day", "-views")
        constraints = [
            models.UniqueConstraint(
                fields=("day", "route", "language", "referrer_host", "device", "is_bot"),
                name="analytics_dailystat_unique_bucket",
            )
        ]
        indexes = [models.Index(fields=["-day", "is_bot"], name="analytics_day_bot_idx")]

    def __str__(self) -> str:
        return f"{self.day} · {self.route} · {self.views}"


class PageView(models.Model):
    visitor_id = models.CharField("visitor", max_length=32)
    session_id = models.CharField("visit", max_length=32)
    page_id = models.CharField("page read", max_length=32, unique=True)
    path = models.CharField("address", max_length=200, help_text="No parameters or fragment.")
    route = models.CharField("page", max_length=120)
    language = models.CharField("language", max_length=8)
    referrer = models.CharField("source", max_length=200, blank=True, help_text="No parameters.")
    device = models.CharField("device", max_length=10, choices=Device.choices)
    started_at = models.DateTimeField("started at")
    ended_at = models.DateTimeField("ended at")
    engaged_ms = models.PositiveIntegerField("reading time (ms)", default=0)
    scroll_depth = models.PositiveSmallIntegerField("scroll depth (%)", default=0)
    created_at = models.DateTimeField("recorded at", auto_now_add=True)

    class Meta:
        verbose_name = "page read"
        verbose_name_plural = "page reads"
        ordering = ("-started_at",)
        indexes = [
            models.Index(fields=["visitor_id"], name="analytics_pv_visitor_idx"),
            models.Index(fields=["created_at"], name="analytics_pv_created_idx"),
            models.Index(fields=["-started_at"], name="analytics_pv_started_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.path} · {self.started_at:%Y-%m-%d %H:%M}"
