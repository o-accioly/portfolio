from datetime import date

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import translation

from apps.profile import selectors
from apps.profile.models import CareerTrack, Profile
from apps.skills.models import SkillGroup


class SelectorTests(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def test_profile_is_cached_and_an_edit_shows_on_the_next_read(self) -> None:
        selectors.profile()
        with self.assertNumQueries(0):
            selectors.profile()
        profile = Profile.get_solo()
        profile.alias = "someone-else"
        profile.save()
        self.assertEqual(selectors.profile().alias, "someone-else")

    def test_timeline_places_each_lane_as_a_css_share_of_the_span(self) -> None:
        start, today = date(2020, 1, 1), date(2024, 1, 1)
        group = SkillGroup.objects.first()
        CareerTrack.objects.all().delete()
        CareerTrack.objects.create(key="half", name="Half", role="Dev", group=group, start=date(2022, 1, 1))
        with translation.override("pt-br"):
            timeline = selectors.timeline(today, "now", start)
        (lane,) = timeline["lanes"]
        # A string with a dot whatever the language: templates would localise a float.
        self.assertEqual(lane["left"], f"{731 / 1461 * 100:.3f}%")
        self.assertEqual(lane["width"], f"{730 / 1461 * 100:.3f}%")
        self.assertTrue(lane["running"])
        self.assertEqual(lane["to"], "now")
        self.assertEqual([year["year"] for year in timeline["years"]], [2020, 2021, 2022, 2023, 2024])


class AdminTests(TestCase):
    def setUp(self) -> None:
        user = get_user_model().objects.create_superuser("admin", "admin@example.test", "a-long-test-password")
        self.client.force_login(user)

    def test_track_changelist_queries_do_not_grow_with_rows(self) -> None:
        url = reverse("admin:profile_careertrack_changelist")
        with CaptureQueriesContext(connection) as few:
            self.assertEqual(self.client.get(url).status_code, 200)
        group = SkillGroup.objects.first()
        for index in range(5):
            CareerTrack.objects.create(
                key=f"extra-{index}", name=f"Extra {index}", role="Dev", group=group, start=date(2020, 1, 1)
            )
        with CaptureQueriesContext(connection) as many:
            self.client.get(url)
        self.assertEqual(len(few), len(many))
