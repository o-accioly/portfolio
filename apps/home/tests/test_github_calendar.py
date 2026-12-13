from datetime import date, timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase

from apps.home.github_calendar import CACHE_KEY, CalendarParser


class PublicCalendarTests(SimpleTestCase):
    def setUp(self):
        cache.delete_many([CACHE_KEY, f"{CACHE_KEY}:refresh"])

    def test_real_dates_are_sorted_and_only_numeric_levels_are_rendered(self):
        year = [date(2025, 12, 14) + timedelta(days=i) for i in range(365)]
        parser = CalendarParser()
        parser.feed('<h2 id="js-contribution-activity-description">1,234 contributions in the last year</h2>')
        for day in reversed(year):
            parser.feed(f'<td data-date="{day}" data-level="2" onclick="wrong"></td>')
        svg = parser.render()
        self.assertIn("1234 · GitHub", svg)
        self.assertEqual(svg.count('fill="#00894e"'), 365)
        self.assertNotIn("onclick", svg)
        parser.days.pop(year[1])
        with self.assertRaises(ValueError):
            parser.render()

    @patch("apps.home.github_calendar.refresh", side_effect=TimeoutError)
    def test_unavailable_github_serves_a_dated_snapshot_and_throttles_retries(self, refresh):
        url = "/github/contributions.svg"
        response = self.client.get(url)
        self.assertEqual(response["Content-Type"], "image/svg+xml")
        self.assertContains(response, "<title")
        self.assertContains(response, "GitHub")
        cache.set(CACHE_KEY, "<svg>last good</svg>")
        self.assertContains(self.client.get(url), "last good")
        self.assertEqual(refresh.call_count, 1)
