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

from django.contrib import admin, messages
from django.db.models import QuerySet, Sum
from django.http import HttpRequest
from django.utils import timezone

from apps.core.admin import BaseAdmin, confirm_action, period_filter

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
    routes = (
        DailyStat.objects.filter(day__gte=start, is_bot=False)
        .values("route")
        .annotate(total=Sum("views"))
        .order_by("-total")[:10]
    )
    top: list[dict[str, Any]] = [dict(row) for row in routes]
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


class EngagementFilter(admin.SimpleListFilter):
    title = "reading"
    parameter_name = "reading"

    def lookups(self, request, model_admin):
        return (("bounce", "Under 5 s"), ("read", "5 s to 1 min"), ("deep", "Over 1 min"))

    def queryset(self, request, queryset):
        match self.value():
            case "bounce":
                return queryset.filter(engaged_ms__lt=5_000)
            case "read":
                return queryset.filter(engaged_ms__gte=5_000, engaged_ms__lt=60_000)
            case "deep":
                return queryset.filter(engaged_ms__gte=60_000)
        return queryset


class ScrollFilter(admin.SimpleListFilter):
    title = "scroll depth"
    parameter_name = "scroll"

    def lookups(self, request, model_admin):
        return (("top", "First screen only (< 25%)"), ("half", "Half way (25–74%)"), ("end", "To the end (75%+)"))

    def queryset(self, request, queryset):
        match self.value():
            case "top":
                return queryset.filter(scroll_depth__lt=25)
            case "half":
                return queryset.filter(scroll_depth__gte=25, scroll_depth__lt=75)
            case "end":
                return queryset.filter(scroll_depth__gte=75)
        return queryset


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
    list_filter = (period_filter("day"), "is_bot", "device", "language", "route")
    date_hierarchy = "day"
    search_fields = ("route", "referrer_host")
    search_help_text = "Search by page (route name) or source domain."
    ordering = ("-day", "-views")
    show_full_result_count = False
    list_per_page = 100

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def changelist_view(self, request: HttpRequest, extra_context: dict[str, Any] | None = None):
        return super().changelist_view(request, {**(extra_context or {}), "chart": chart()})


@admin.register(PageView)
class PageViewAdmin(ReadOnlyAdmin):
    list_display = ("started_at", "route", "path", "language", "device", "engaged_seconds", "scroll_depth", "visitor")
    list_filter = (period_filter("started_at"), EngagementFilter, ScrollFilter, "device", "language")
    date_hierarchy = "started_at"
    search_fields = ("^visitor_id", "path")
    search_help_text = "Search by the start of the visitor code or by address."
    show_full_result_count = False
    list_per_page = 100
    ordering = ("-started_at", "-pk")
    actions = ("erase_visitors",)
    fields = (
        "started_at",
        "ended_at",
        "route",
        "path",
        "language",
        "device",
        "referrer",
        "engaged_ms",
        "scroll_depth",
        "visitor_id",
        "session_id",
        "page_id",
    )
    readonly_fields = fields

    @admin.action(description="Erase every reading of these visitors (erasure request)", permissions=["delete"])
    def erase_visitors(self, request: HttpRequest, queryset: QuerySet[PageView]):
        visitors = sorted(set(queryset.values_list("visitor_id", flat=True)))
        rows = PageView.objects.filter(visitor_id__in=visitors)
        page = confirm_action(
            self,
            request,
            queryset,
            title="Erase visitors' reading data",
            consequences=[
                f"Every reading row of {len(visitors)} visitor code(s) is deleted, not only the selected ones "
                f"({rows.count()} row(s) in all).",
                "The daily counts stay: they hold nothing that points at a visitor.",
                "This cannot be undone.",
            ],
            confirm_label="Erase",
        )
        if page is not None:
            return page
        deleted, _ = rows.delete()
        self.message_user(request, f"{deleted} reading row(s) erased for {len(visitors)} visitor(s).", messages.WARNING)
        return None

    @admin.display(description="reading (s)", ordering="engaged_ms")
    def engaged_seconds(self, obj: PageView) -> str:
        return f"{obj.engaged_ms / 1000:.0f}"

    @admin.display(description="visitor", ordering="visitor_id")
    def visitor(self, obj: PageView) -> str:
        return obj.visitor_id[:8]
