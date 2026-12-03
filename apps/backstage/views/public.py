"""Audience (daily aggregates, nothing personal) and consent records (read-only, CSV export)."""

from __future__ import annotations

import csv
from datetime import datetime, time, timedelta
from typing import Any

from django.db import transaction
from django.db.models import Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.generic import TemplateView

from apps.analytics.models import DailyStat
from apps.consent.models import ConsentRecord
from apps.core.text import csv_cell

from ..audit import record_audit
from ..listing import BackstageListView, Filter
from ..mixins import Gated

EXPORT_LIMIT = 50_000


def since(days: int) -> datetime:
    """Midnight (local time) `days - 1` days ago: "7 days" includes today."""
    start = timezone.localdate() - timedelta(days=days - 1)
    return timezone.make_aware(datetime.combine(start, time.min))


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


def period_trend(now: int, before: int, days: int) -> str:
    """`+12% on the previous 30 days`, or a plain sentence when there is nothing to compare with."""
    if not before:
        return f"nothing in the {days} days before" if now else "no visits yet"
    change = round((now - before) / before * 100)
    return f"same as the {days} days before" if change == 0 else f"{change:+d}% on the {days} days before"


class AnalyticsView(Gated, TemplateView):
    module = "analytics"
    template_name = "backstage/analytics.html"
    title = "Audience"
    nav_key = "analytics"
    PERIODS = {"7": 7, "30": 30, "90": 90}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        period = self.request.GET.get("days") if self.request.GET.get("days") in self.PERIODS else "30"
        days = self.PERIODS[period]
        start = timezone.localdate() - timedelta(days=days - 1)
        human = DailyStat.objects.filter(day__gte=start, is_bot=False)

        def top(field: str, limit: int = 8) -> list[dict[str, Any]]:
            return list(human.values(field).annotate(total=Sum("views")).order_by("-total", field)[:limit])

        total = human.aggregate(n=Sum("views"))["n"] or 0
        bots = DailyStat.objects.filter(day__gte=start, is_bot=True).aggregate(n=Sum("views"))["n"] or 0
        before = (
            DailyStat.objects.filter(day__gte=start - timedelta(days=days), day__lt=start, is_bot=False).aggregate(
                n=Sum("views")
            )["n"]
            or 0
        )
        routes = top("route")
        context.update(
            stats=[
                {"label": "Views", "value": total, "scope": "people", "hint": period_trend(total, before, days)},
                {
                    "label": "Daily average",
                    "value": f"{total / days:.1f}",
                    "scope": f"over {days} days",
                    "hint": "every day counted, empty ones too",
                },
                {
                    "label": "Top page",
                    "value": routes[0]["total"] if routes else 0,
                    "scope": "views",
                    "hint": routes[0]["route"] if routes else "no visits yet",
                },
                {
                    "label": "Bots",
                    "value": bots,
                    "scope": "not in the total",
                    "hint": f"{round(bots / (bots + total) * 100)}% of all requests" if bots + total else "none",
                },
            ],
        )
        context.update(
            period=period,
            periods=[{"value": k, "label": f"{v} days", "current": k == period} for k, v in self.PERIODS.items()],
            series=daily_series(days),
            total=total,
            bots=bots,
            routes=routes,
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
    title = "Consent records"
    nav_key = "consent"
    caption = "Consent records, newest first"
    search_fields = ("anon_id", "policy_version")
    search_label = "Search by anonymous id or version"
    paginate_by = 50
    filters = (
        Filter(
            param="action",
            label="Action",
            choices=lambda: list(ConsentRecord.Action.choices),
            apply=lambda qs, value: qs.filter(action=value),
        ),
        Filter(
            param="version",
            label="Policy version",
            choices=lambda: [
                (v, v)
                for v in ConsentRecord.objects.order_by("-policy_version")
                .values_list("policy_version", flat=True)
                .distinct()[:20]
            ],
            apply=lambda qs, value: qs.filter(policy_version=value),
        ),
        Filter(
            param="period",
            label="Period",
            choices=lambda: [("1", "Today"), ("7", "7 days"), ("30", "30 days"), ("90", "90 days")],
            apply=lambda qs, value: qs.filter(created_at__gte=since(int(value))),
        ),
    )
    sorts = {"when": ("When", "created_at"), "action": ("Action", "action")}
    default_sort = "-when"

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
                target_repr=f"{len(rows)} record(s)",
                changes={"filters": [None, {k: v for k, v in request.GET.items() if k != "page"}]},
            )
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
        response["Content-Disposition"] = f'attachment; filename="consent-records-{stamp}.csv"'
        response.write("﻿")  # spreadsheet software reads UTF-8 right with a BOM
        writer = csv.writer(response)
        writer.writerow(["recorded_at", "anonymous_id", "action", "analytics", "policy_version"])
        for record in rows:
            writer.writerow(
                [
                    csv_cell(timezone.localtime(record.created_at).isoformat()),
                    csv_cell(record.anon_id),
                    csv_cell(record.action),
                    csv_cell("yes" if record.analytics else "no"),
                    csv_cell(record.policy_version),
                ]
            )
        return response


class ConsentDetailView(Gated, TemplateView):
    """One proof: what was chosen, under which policy version, and the same visitor's other choices.

    Only the anonymous id links the rows; the IP hash stays out of the console (the admin keeps it
    for a superuser answering a legal request).
    """

    module = "consent"
    template_name = "backstage/consent/detail.html"
    nav_key = "consent"

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        self.record = get_object_or_404(
            ConsentRecord.objects.only(
                "pk", "anon_id", "action", "categories", "policy_version", "created_at", "user_agent"
            ),
            pk=kwargs["pk"],
        )
        return super().get(request, *args, **kwargs)

    def get_title(self) -> str:
        return f"{self.record.get_action_display()} · {self.record.anon_id[:8]}"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        categories = self.record.categories if isinstance(self.record.categories, dict) else {}
        context.update(
            record=self.record,
            categories=sorted(categories.items()),
            history=ConsentRecord.objects.filter(anon_id=self.record.anon_id)
            .exclude(pk=self.record.pk)
            .only("pk", "action", "policy_version", "created_at")
            .order_by("-created_at")[:20],
        )
        return context
