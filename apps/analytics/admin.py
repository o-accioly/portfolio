"""Analytics in the admin: the daily aggregates as a small dashboard, reading rows read-only.

The `DailyStat` changelist opens with a server-rendered bar chart of the last 30 days (people and
bots apart) and the most visited pages, from two grouped queries; every number the SVG needs is
formatted here, so template localisation never touches it. Both lists are read-only: aggregates
come from the flush, reading rows from the beacon. Reading rows can be deleted by hand to answer
an erasure request.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.contrib import admin
from django.db.models import Sum
from django.http import HttpRequest
from django.utils import timezone

from apps.core.admin import BaseAdmin

from .models import DailyStat, PageView

CHART_DAYS = 30
CHART_HEIGHT = 120
BAR_STEP = 10


def chart(today=None) -> dict[str, Any]:
    today = today or timezone.localdate()
    start = today - timedelta(days=CHART_DAYS - 1)
    totals: dict[tuple[Any, bool], int] = {
        (row["day"], row["is_bot"]): row["total"]
        for row in DailyStat.objects.filter(day__gte=start)
        .values("day", "is_bot")
        .annotate(total=Sum("views"))
        .order_by()
    }
    days = [start + timedelta(days=offset) for offset in range(CHART_DAYS)]
    peak = max([totals.get((day, False), 0) + totals.get((day, True), 0) for day in days] + [1])
    bars = []
    for index, day in enumerate(days):
        people, bots = totals.get((day, False), 0), totals.get((day, True), 0)
        people_h = people / peak * CHART_HEIGHT
        bots_h = bots / peak * CHART_HEIGHT
        bars.append(
            {
                "day": day,
                "people": people,
                "bots": bots,
                "x": f"{index * BAR_STEP + 1:.0f}",
                "people_y": f"{CHART_HEIGHT - people_h:.2f}",
                "people_h": f"{people_h:.2f}",
                "bots_y": f"{CHART_HEIGHT - people_h - bots_h:.2f}",
                "bots_h": f"{bots_h:.2f}",
                "label": index % 5 == 0 or index == CHART_DAYS - 1,
                "label_x": f"{index * BAR_STEP + 5:.0f}",
            }
        )
    top = list(
        DailyStat.objects.filter(day__gte=start, is_bot=False)
        .values("route")
        .annotate(total=Sum("views"))
        .order_by("-total")[:10]
    )
    top_peak = max([row["total"] for row in top] + [1])
    for row in top:
        row["width"] = f"{row['total'] / top_peak * 100:.1f}%"
    return {
        "bars": bars,
        "peak": peak,
        "people_total": sum(bar["people"] for bar in bars),
        "bots_total": sum(bar["bots"] for bar in bars),
        "top_routes": top,
        "width": str(CHART_DAYS * BAR_STEP),
        "height": str(CHART_HEIGHT),
        "start": start,
        "end": today,
    }


class ReadOnlyAdmin(BaseAdmin):
    """No add or change; delete stays where an erasure request needs it (see each admin)."""

    save_on_top = False

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(DailyStat)
class DailyStatAdmin(ReadOnlyAdmin):
    change_list_template = "admin/analytics/dailystat/change_list.html"
    list_display = ("day", "route", "language", "referrer_host", "device", "is_bot", "views")
    list_filter = ("is_bot", "device", "language", "route")
    date_hierarchy = "day"
    search_fields = ("route", "referrer_host")
    list_per_page = 100

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def changelist_view(self, request: HttpRequest, extra_context: dict[str, Any] | None = None):
        return super().changelist_view(request, {**(extra_context or {}), "chart": chart()})


@admin.register(PageView)
class PageViewAdmin(ReadOnlyAdmin):
    list_display = ("started_at", "route", "path", "language", "device", "engaged_seconds", "scroll_depth", "visitor")
    list_filter = ("device", "language", "started_at")
    date_hierarchy = "started_at"
    search_fields = ("^visitor_id", "path")
    show_full_result_count = False
    list_per_page = 100

    @admin.display(description="leitura (s)", ordering="engaged_ms")
    def engaged_seconds(self, obj: PageView) -> str:
        return f"{obj.engaged_ms / 1000:.0f}"

    @admin.display(description="visitante", ordering="visitor_id")
    def visitor(self, obj: PageView) -> str:
        return obj.visitor_id[:8]
