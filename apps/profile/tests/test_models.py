from django.db import IntegrityError
from django.test import TestCase

from apps.profile.models import CareerTrack, Profile


class ProfileTests(TestCase):
    def test_profile_is_a_singleton(self) -> None:
        profile = Profile.get_solo()
        self.assertEqual(Profile.get_solo().pk, profile.pk)
        profile.delete()
        self.assertEqual(Profile.objects.count(), 1)

    def test_track_cannot_end_before_it_starts(self) -> None:
        track = CareerTrack.objects.exclude(end=None).first()
        track.end = track.start.replace(year=track.start.year - 1)
        with self.assertRaises(IntegrityError):
            track.save()
