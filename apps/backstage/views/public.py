"""Audience (daily aggregates, nothing personal) and consent records (read-only, CSV export)."""

from __future__ import annotations

import csv
from datetime import timedelta
from typing import Any

from django.db import transaction
from django.db.models import Sum
from django.http import HttpRequest, HttpResponse
from django.utils import timezone
from django.views.generic import TemplateView

from apps.analytics.models import DailyStat
from apps.consent.models import ConsentRecord

from ..audit import record_audit
from ..listing import BackstageListView, Filter
from ..mixins import Gated

#: A cell starting with one of these is read as a formula by spreadsheet software.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n", "|", "%")
EXPORT_LIMIT = 50_000


def csv_cell(value: Any) -> str:
    """Neutralise spreadsheet formulas (OWASP: prefix with a quote) and flatten line breaks."""
    text = "" if value is None else str(value)
    if text.startswith(FORMULA_PREFIXES):
        text = "'" + text
    return text.replace("\r", " ").replace("\n", " ")


def daily_series(days: int) -> list[dict[str, Any]]:
    """Human page views per day for the last `days` days, oldest first, with a bar height in %."""
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    rows = dict(
        DailyStat.objects.filter(day__gte=start, is_bot=False)
        .values("day")
        .annotate(total=Sum("views"))
        .values_list("day", "total")
    )
    series = [{"day": start + timedelta(days=i), "views": rows.get(start + timedelta(days=i), 0)} for i in range(days)]
    peak = max((item["views"] for item in series), default=0) or 1
    for item in series:
        # A CSS value built here: templates would localise the decimal mark (CLAUDE.md, rule 5).
        item["height"] = f"{round(item['views'] / peak * 100, 1)}%"
    return series


class AnalyticsView(Gated, TemplateView):
    module = "analytics"
    template_name = "backstage/analytics.html"
    title = "Audiência"
    nav_key = "analytics"
    PERIODS = {"7": 7, "30": 30, "90": 90}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        period = self.request.GET.get("dias") if self.request.GET.get("dias") in self.PERIODS else "30"
        days = self.PERIODS[period]
        start = timezone.localdate() - timedelta(days=days - 1)
        human = DailyStat.objects.filter(day__gte=start, is_bot=False)

        def top(field: str, limit: int = 8) -> list[dict[str, Any]]:
            return list(human.values(field).annotate(total=Sum("views")).order_by("-total", field)[:limit])

        total = human.aggregate(n=Sum("views"))["n"] or 0
        bots = DailyStat.objects.filter(day__gte=start, is_bot=True).aggregate(n=Sum("views"))["n"] or 0
        context.update(
            period=period,
            periods=[{"value": k, "label": f"{v} dias", "current": k == period} for k, v in self.PERIODS.items()],
            series=daily_series(days),
            total=total,
            bots=bots,
            routes=top("route"),
            referrers=top("referrer_host"),
            devices=top("device", 4),
            languages=top("language", 4),
        )
        return context


class ConsentListView(BackstageListView):
    module = "consent"
    write_action = "export"
    template_name = "backstage/consent/list.html"
    partial_template_name = "backstage/consent/_results.html"
    title = "Consentimentos"
    nav_key = "consent"
    caption = "Registros de consentimento, do mais recente"
    search_fields = ("anon_id", "policy_version")
    search_label = "Buscar por identificador anônimo ou versão"
    paginate_by = 50
    filters = (
        Filter(
            param="acao",
            label="Ação",
            choices=lambda: list(ConsentRecord.Action.choices),
            apply=lambda qs, value: qs.filter(action=value),
        ),
        Filter(
            param="versao",
            label="Versão da política",
            choices=lambda: [
                (v, v)
                for v in ConsentRecord.objects.order_by("-policy_version")
                .values_list("policy_version", flat=True)
                .distinct()[:20]
            ],
            apply=lambda qs, value: qs.filter(policy_version=value),
        ),
    )
    sorts = {"quando": ("Quando", "created_at"), "acao": ("Ação", "action")}
    default_sort = "-quando"

    def base_queryset(self):
        return ConsentRecord.objects.only(
            "pk", "anon_id", "action", "categories", "policy_version", "created_at", "user_agent"
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["can_export"] = self.can("consent.export")
        context["export_limit"] = EXPORT_LIMIT
        return context

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        """CSV of the records matching the current filters (the IP hash and the browser stay out)."""
        rows = list(self.get_queryset()[:EXPORT_LIMIT])
        with transaction.atomic():
            record_audit(
                request,
                "consent.export",
                target_repr=f"{len(rows)} registro(s)",
                changes={"filters": [None, {k: v for k, v in request.GET.items() if k != "page"}]},
            )
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
        response["Content-Disposition"] = f'attachment; filename="consentimentos-{stamp}.csv"'
        response.write("﻿")  # spreadsheet software reads the accents right with a BOM
        writer = csv.writer(response)
        writer.writerow(["registrado_em", "identificador_anonimo", "acao", "medicao", "versao_politica"])
        for record in rows:
            writer.writerow(
                [
                    csv_cell(timezone.localtime(record.created_at).isoformat()),
                    csv_cell(record.anon_id),
                    csv_cell(record.action),
                    csv_cell("sim" if record.analytics else "não"),
                    csv_cell(record.policy_version),
                ]
            )
        return response
