"""The health check: what the container probe and the release workflow read."""

from __future__ import annotations

import os
from unittest import mock

from django.test import TestCase

from apps.core.version import APP_VERSION

SHA = "0123456789abcdef0123456789abcdef01234567"


class HealthTests(TestCase):
    def get(self, commit: str | None) -> dict:
        env = {k: v for k, v in os.environ.items() if k != "APP_GIT_SHA"}
        if commit is not None:
            env["APP_GIT_SHA"] = commit
        with mock.patch.dict(os.environ, env, clear=True):
            response = self.client.get("/health/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-cache", response.headers["Cache-Control"])
        return response.json()

    def test_reports_version_and_build_commit(self) -> None:
        self.assertEqual(self.get(SHA), {"status": "ok", "version": APP_VERSION, "commit": SHA})

    def test_unknown_without_a_build_commit(self) -> None:
        self.assertEqual(self.get(None)["commit"], "unknown")
        self.assertEqual(self.get("unknown")["commit"], "unknown")

    def test_only_a_git_hash_is_echoed(self) -> None:
        for value in ("<script>", "abc", SHA + "0", "main\nX-Evil: 1"):
            with self.subTest(value=value):
                self.assertEqual(self.get(value)["commit"], "unknown")

    def test_short_hash_is_kept(self) -> None:
        self.assertEqual(self.get(SHA[:12].upper())["commit"], SHA[:12])

    def test_only_safe_methods(self) -> None:
        self.assertEqual(self.client.post("/health/").status_code, 405)
