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
    DESKTOP = "desktop", "Computador"
    TABLET = "tablet", "Tablet"
    MOBILE = "mobile", "Celular"
    BOT = "bot", "Robô"


class DailyStat(models.Model):
    day = models.DateField("dia")
    route = models.CharField("página", max_length=120, help_text="Nome da rota, nunca o endereço com parâmetros.")
    language = models.CharField("idioma", max_length=8)
    referrer_host = models.CharField("origem", max_length=100, help_text="Domínio de origem, 'direct' ou 'internal'.")
    device = models.CharField("aparelho", max_length=10, choices=Device.choices)
    is_bot = models.BooleanField("robô", default=False)
    views = models.PositiveIntegerField("visitas", default=0)

    class Meta:
        verbose_name = "estatística diária"
        verbose_name_plural = "estatísticas diárias"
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
    visitor_id = models.CharField("visitante", max_length=32)
    session_id = models.CharField("visita", max_length=32)
    page_id = models.CharField("leitura", max_length=32, unique=True)
    path = models.CharField("endereço", max_length=200, help_text="Sem parâmetros nem fragmento.")
    route = models.CharField("página", max_length=120)
    language = models.CharField("idioma", max_length=8)
    referrer = models.CharField("origem", max_length=200, blank=True, help_text="Sem parâmetros.")
    device = models.CharField("aparelho", max_length=10, choices=Device.choices)
    started_at = models.DateTimeField("início")
    ended_at = models.DateTimeField("fim")
    engaged_ms = models.PositiveIntegerField("tempo de leitura (ms)", default=0)
    scroll_depth = models.PositiveSmallIntegerField("rolagem (%)", default=0)
    created_at = models.DateTimeField("registrado em", auto_now_add=True)

    class Meta:
        verbose_name = "leitura de página"
        verbose_name_plural = "leituras de página"
        ordering = ("-started_at",)
        indexes = [
            models.Index(fields=["visitor_id"], name="analytics_pv_visitor_idx"),
            models.Index(fields=["created_at"], name="analytics_pv_created_idx"),
            models.Index(fields=["-started_at"], name="analytics_pv_started_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.path} · {self.started_at:%Y-%m-%d %H:%M}"
