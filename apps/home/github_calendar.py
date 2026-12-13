"""Render only public contribution levels from the author's calendar. No GitHub token is needed."""

import re
from contextlib import closing
from datetime import date, timedelta
from functools import cache as memoize
from html.parser import HTMLParser
from http.client import HTTPException, HTTPSConnection
from pathlib import Path

from django.core.cache import cache
from django.http import HttpRequest, HttpResponse
from django.template.loader import render_to_string
from django.views.decorators.http import require_safe

SNAPSHOT = Path(__file__).with_name("github_calendar.svg")
CACHE_KEY = "public-github-calendar:v1"
DAY = 86400
LIMIT = 1024 * 1024
COLORS = ("#26323b", "#005f38", "#00894e", "#38b765", "#93df75")


class CalendarParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.days: dict[date, int] = {}
        self.total: int | None = None
        self.in_heading = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        fields = dict(attrs)
        if tag == "h2":
            self.in_heading = fields.get("id") == "js-contribution-activity-description"
        if tag == "td" and fields.get("data-level") in ("0", "1", "2", "3", "4"):
            self.days[date.fromisoformat(fields.get("data-date") or "")] = int(fields.get("data-level") or "0")

    def handle_endtag(self, tag: str) -> None:
        if tag == "h2":
            self.in_heading = False

    def handle_data(self, data: str) -> None:
        if self.in_heading and (match := re.search(r"([0-9][0-9,]*)\s+contributions?\b", data)):
            self.total = int(match[1].replace(",", ""))

    def render(self) -> str:
        days = sorted(self.days)
        if self.total is None or not 365 <= len(days) <= 366 or (days[-1] - days[0]).days != len(days) - 1:
            raise ValueError("Incomplete contribution calendar")
        start = days[0] - timedelta(days=(days[0].weekday() + 1) % 7)
        cells = []
        months = []
        for day in days:
            week, weekday = divmod((day - start).days, 7)
            x = 10 + 12 * week
            cells.append((x, 28 + 12 * weekday, COLORS[self.days[day]]))
            if day.day == 1:
                months.append((x, day.strftime("%m")))
        return render_to_string(
            "home/github_calendar.svg",
            {
                "cells": cells,
                "months": months,
                "first": days[0].isoformat(),
                "last": days[-1].isoformat(),
                "total": str(self.total),
            },
        )


def refresh() -> str:
    with closing(HTTPSConnection("github.com", timeout=3)) as connection:
        connection.request(
            "GET",
            "/users/o-accioly/contributions",
            headers={"User-Agent": "oAccioly-portfolio", "Accept-Language": "en"},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Public calendar unavailable")
        source = response.read(LIMIT + 1)
    if len(source) > LIMIT:
        raise ValueError("Calendar response too large")
    parser = CalendarParser()
    parser.feed(source.decode("utf-8"))
    return parser.render()


@memoize
def bundled_calendar() -> str:
    return SNAPSHOT.read_text(encoding="utf-8")


@require_safe
def calendar_image(request: HttpRequest) -> HttpResponse:
    # One request refreshes per day. Concurrent readers and network failures get the dated last good image.
    if cache.add(f"{CACHE_KEY}:refresh", True, DAY):
        try:
            cache.set(CACHE_KEY, refresh(), timeout=None)
        except (OSError, HTTPException, ValueError):
            cache.set(f"{CACHE_KEY}:refresh", True, 15 * 60)
    image = cache.get(CACHE_KEY) or bundled_calendar()
    return HttpResponse(image, content_type="image/svg+xml", headers={"Cache-Control": "public, max-age=900"})
