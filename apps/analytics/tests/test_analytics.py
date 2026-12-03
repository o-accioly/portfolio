import json
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone, translation

from apps.analytics import aggregates
from apps.analytics.models import DailyStat, PageView
from apps.consent.models import ConsentRecord

ORIGIN = {"origin": "http://testserver"}
BROWSER = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"
PAGE_ID = "a" * 32
SESSION_ID = "b" * 32


def url(name: str, **kwargs) -> str:
    with translation.override("pt-br"):
        return reverse(name, kwargs=kwargs or None)


class AnalyticsTestCase(TestCase):
    def setUp(self) -> None:
        cache.clear()
        aggregates._memory_drain()

    def choose(self, choice: str) -> None:
        response = self.client.post(
            reverse("consent:submit"),
            {"choice": choice},
            headers={**ORIGIN, "accept": "application/json"},
        )
        self.assertEqual(response.status_code, 200)

    def beacon(self, payload: dict | None = None, *, headers=None, raw: bytes | None = None):
        body = (
            raw
            if raw is not None
            else json.dumps(
                {
                    "page": PAGE_ID,
                    "session": SESSION_ID,
                    "path": url("home:stack") + "?utm_source=newsletter#story",
                    "referrer": "https://www.linkedin.com/feed/?trk=abc",
                    "duration": 42000,
                    "engaged": 30000,
                    "scroll": 80,
                    "viewport": 390,
                    **(payload or {}),
                }
            ).encode()
        )
        return self.client.generic(
            "POST",
            reverse("analytics:beacon"),
            body,
            content_type="text/plain",
            headers={**ORIGIN, "user-agent": BROWSER, **(headers or {})},
        )


class BeaconConsentTests(AnalyticsTestCase):
    def test_without_any_choice_nothing_is_stored(self) -> None:
        self.assertEqual(self.beacon().status_code, 204)
        self.assertFalse(PageView.objects.exists())

    def test_reject_means_no_page_view_ever(self) -> None:
        self.choose("reject")
        for _ in range(3):
            self.assertEqual(self.beacon().status_code, 204)
        self.client.get(url("home:stack"))
        self.assertFalse(PageView.objects.exists())

    def test_accept_then_beacon_creates_one_page_view_without_query_strings(self) -> None:
        self.choose("accept")
        self.assertEqual(self.beacon().status_code, 204)
        view = PageView.objects.get()
        self.assertEqual(view.path, url("home:stack"))
        self.assertEqual(view.route, "home:stack")
        self.assertEqual(view.language, "pt-br")
        self.assertEqual(view.referrer, "https://www.linkedin.com/feed/")
        self.assertEqual(view.device, "mobile")
        self.assertEqual(view.engaged_ms, 30000)
        self.assertEqual(view.scroll_depth, 80)
        self.assertRegex(view.visitor_id, r"^[a-f0-9]{32}$")
        # The same page sent again (another visibility change) updates the row.
        self.beacon({"engaged": 35000, "scroll": 100})
        view = PageView.objects.get()
        self.assertEqual((view.engaged_ms, view.scroll_depth), (35000, 100))

    def test_withdrawal_deletes_the_visitors_rows_and_rotates_the_id(self) -> None:
        self.choose("accept")
        self.beacon()
        self.beacon({"page": "c" * 32})
        first_visitor = PageView.objects.values_list("visitor_id", flat=True).first()
        PageView.objects.create(
            visitor_id="f" * 32,
            session_id=SESSION_ID,
            page_id="d" * 32,
            path="/",
            route="home:index",
            language="en",
            device="desktop",
            started_at=timezone.now(),
            ended_at=timezone.now(),
        )
        self.choose("reject")
        self.assertEqual(ConsentRecord.objects.order_by("-created_at", "-pk").first().action, "withdraw")
        self.assertFalse(PageView.objects.filter(visitor_id=first_visitor).exists())
        self.assertTrue(PageView.objects.filter(visitor_id="f" * 32).exists())  # someone else's row stays
        self.assertEqual(self.beacon({"page": "e" * 32}).status_code, 204)
        self.assertFalse(PageView.objects.filter(page_id="e" * 32).exists())
        self.choose("accept")
        self.beacon({"page": "e" * 32})
        self.assertNotEqual(PageView.objects.get(page_id="e" * 32).visitor_id, first_visitor)


class BeaconGuardTests(AnalyticsTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.choose("accept")

    def test_cross_origin_is_refused(self) -> None:
        response = self.beacon(headers={"origin": "https://evil.example"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(PageView.objects.exists())

    def test_oversized_body_is_refused(self) -> None:
        response = self.beacon(raw=b"{" + b" " * 3000 + b"}")
        self.assertEqual(response.status_code, 413)

    def test_invalid_fields_are_refused(self) -> None:
        for payload in ({"page": "not-an-id"}, {"path": "/painel/"}, {"path": "/nowhere/"}, {"path": "https://x/"}):
            with self.subTest(payload=payload):
                self.assertEqual(self.beacon(payload).status_code, 400)
        self.assertEqual(self.beacon(raw=b"not json").status_code, 400)
        self.assertFalse(PageView.objects.exists())

    def test_numbers_are_clamped(self) -> None:
        self.beacon({"engaged": 10**12, "duration": 5000, "scroll": 900})
        view = PageView.objects.get()
        self.assertEqual(view.engaged_ms, 5000)
        self.assertEqual(view.scroll_depth, 100)


class AggregateTests(AnalyticsTestCase):
    def test_page_views_are_counted_by_route_never_by_path_or_query(self) -> None:
        self.client.get(url("home:stack") + "?utm_source=x&email=someone@example.com", headers={"user-agent": BROWSER})
        self.client.get(
            url("home:stack"),
            headers={"user-agent": BROWSER, "referer": "https://www.google.com/search?q=gabriel"},
        )
        self.client.get(url("home:index"), headers={"user-agent": "Googlebot/2.1 (+http://www.google.com/bot.html)"})
        aggregates.flush()
        rows = list(DailyStat.objects.values("route", "language", "referrer_host", "device", "is_bot", "views"))
        for row in rows:
            for value in row.values():
                self.assertNotIn("?", str(value))
                self.assertNotIn("@", str(value))
                self.assertNotIn("/", str(value))
        about = DailyStat.objects.filter(route="home:stack")
        self.assertEqual(sum(row.views for row in about), 2)
        self.assertEqual(set(about.values_list("referrer_host", flat=True)), {"direct", "google.com"})
        bot = DailyStat.objects.get(route="home:index")
        self.assertTrue(bot.is_bot)
        self.assertEqual(bot.device, "bot")

    def test_not_counted_404_admin_api_and_machine_files(self) -> None:
        self.client.get("/pt-br/nope/", headers={"user-agent": BROWSER})
        self.client.get(reverse("admin:index"), headers={"user-agent": BROWSER})
        self.client.get("/robots.txt", headers={"user-agent": BROWSER})
        self.client.get("/health/", headers={"user-agent": BROWSER})
        self.client.post(reverse("analytics:beacon"), {}, headers={"user-agent": BROWSER})
        aggregates.flush()
        self.assertFalse(DailyStat.objects.exists())

    def test_flush_adds_to_existing_rows(self) -> None:
        for _ in range(2):
            self.client.get(url("home:stack"), headers={"user-agent": BROWSER})
            aggregates.flush()
        self.assertEqual(DailyStat.objects.get(route="home:stack").views, 2)

    def test_project_pages_keep_the_slug(self) -> None:
        from apps.projects.models import Project

        slug = Project.objects.values_list("slug", flat=True).first()
        self.client.get(url("projects:detail", slug=slug), headers={"user-agent": BROWSER})
        aggregates.flush()
        self.assertTrue(DailyStat.objects.filter(route=f"projects:detail:{slug}").exists())

    def test_flush_command(self) -> None:
        aggregates.count(("home:index", "en", "direct", "desktop", False))
        out = StringIO()
        call_command("analytics_flush", stdout=out)
        self.assertIn("1 visita", out.getvalue())


class PurgeTests(AnalyticsTestCase):
    def test_purge_removes_old_page_views_and_keeps_aggregates(self) -> None:
        now = timezone.now()
        for page, age in (("1" * 32, 400), ("2" * 32, 10)):
            view = PageView.objects.create(
                visitor_id="f" * 32,
                session_id=SESSION_ID,
                page_id=page,
                path="/",
                route="home:index",
                language="en",
                device="desktop",
                started_at=now,
                ended_at=now,
            )
            PageView.objects.filter(pk=view.pk).update(created_at=now - timedelta(days=age))
        DailyStat.objects.create(
            day=(now - timedelta(days=500)).date(),
            route="home:index",
            language="en",
            referrer_host="direct",
            device="desktop",
            views=3,
        )
        call_command("analytics_purge", stdout=StringIO())
        self.assertEqual(list(PageView.objects.values_list("page_id", flat=True)), ["2" * 32])
        self.assertEqual(DailyStat.objects.count(), 1)


class AnalyticsAdminTests(AnalyticsTestCase):
    def setUp(self) -> None:
        super().setUp()
        user = get_user_model().objects.create_superuser("admin", "admin@example.test", "a-long-test-password")
        self.client.force_login(user)

    seeded = 0

    def seed(self, count: int) -> None:
        today = timezone.localdate()
        start, self.seeded = self.seeded, self.seeded + count
        for index in range(start, start + count):
            DailyStat.objects.create(
                day=today - timedelta(days=index % 30),
                route=f"home:page-{index}",
                language="pt-br",
                referrer_host="direct",
                device="desktop",
                is_bot=index % 3 == 0,
                views=index + 1,
            )
            PageView.objects.create(
                visitor_id=f"{index:032x}",
                session_id=SESSION_ID,
                page_id=f"{index + 1000:032x}",
                path="/",
                route="home:index",
                language="en",
                device="desktop",
                started_at=timezone.now(),
                ended_at=timezone.now(),
            )

    def test_dashboard_and_reading_lists_load_with_bounded_queries(self) -> None:
        names = ("admin:analytics_dailystat_changelist", "admin:analytics_pageview_changelist")
        self.seed(1)
        few = {}
        for name in names:
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)
            few[name] = len(queries)
        self.seed(40)
        for name in names:
            with self.subTest(name=name), CaptureQueriesContext(connection) as queries:
                self.client.get(reverse(name))
            self.assertEqual(len(queries), few[name])

    def test_dashboard_draws_the_last_30_days(self) -> None:
        self.seed(5)
        response = self.client.get(reverse("admin:analytics_dailystat_changelist"))
        self.assertContains(response, "<svg")
        self.assertContains(response, "Últimos 30 dias")
        self.assertEqual(len(response.context["chart"]["bars"]), 30)
        self.assertEqual(self.client.get(reverse("admin:analytics_dailystat_add")).status_code, 403)
