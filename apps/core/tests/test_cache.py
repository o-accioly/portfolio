"""The content cache: one version for the whole site, and keys that never outlive a deploy."""

from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from apps.core import cache as content_cache

LOCAL = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


@override_settings(CACHES=LOCAL)
class CachedTests(SimpleTestCase):
    def setUp(self) -> None:
        cache.clear()

    def test_builds_once_per_version(self) -> None:
        build = mock.Mock(return_value=["a"])
        self.assertEqual(content_cache.cached("thing", build, "en"), ["a"])
        self.assertEqual(content_cache.cached("thing", build, "en"), ["a"])
        content_cache.bump_version()
        content_cache.cached("thing", build, "en")
        self.assertEqual(build.call_count, 2)

    def test_none_is_cached_too(self) -> None:
        build = mock.Mock(return_value=None)
        content_cache.cached("missing", build, "en")
        self.assertIsNone(content_cache.cached("missing", build, "en"))
        self.assertEqual(build.call_count, 1)

    def test_a_new_build_does_not_read_what_the_old_one_cached(self) -> None:
        old = content_cache.cached("shape", lambda: {"old": True}, "en")
        with mock.patch.object(content_cache, "BUILD", "newcommit"):
            new = content_cache.cached("shape", lambda: {"new": True}, "en")
        self.assertEqual(old, {"old": True})
        self.assertEqual(new, {"new": True})
