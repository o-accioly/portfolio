"""Tests for scripts/ci/changelog_lint.py and scripts/ci/release_guard.py (stdlib only)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import changelog_lint
import release_guard


class FragmentTests(unittest.TestCase):
    def lint(self, **files: str) -> list[str]:
        with tempfile.TemporaryDirectory() as folder:
            for name, text in files.items():
                (Path(folder) / name).write_text(text, encoding="utf-8")
            with mock.patch.object(changelog_lint, "FRAGMENTS", Path(folder)):
                return changelog_lint.check_fragments()

    def test_a_good_fragment_and_the_readme_pass(self) -> None:
        self.assertEqual(self.lint(**{"faster-pages.improvement.md": "Pages open faster.", "README.md": "x"}), [])

    def test_unknown_type_several_lines_commit_verbs_and_code_fail(self) -> None:
        errors = self.lint(
            **{
                "a.unknown.md": "Text.",
                "b.feature.md": "One.\nTwo.",
                "c.bugfix.md": "Fix the header.",
                "d.feature.md": "A new `flag`.",
            }
        )
        self.assertEqual(
            [error.split(":")[0] for error in errors], ["a.unknown.md", "b.feature.md", "c.bugfix.md", "d.feature.md"]
        )


class ReleaseGuardTests(unittest.TestCase):
    def test_a_tag_outside_the_format_is_refused_before_any_git_call(self) -> None:
        with mock.patch.object(release_guard, "git") as git:
            errors, previous = release_guard.check("1.2.0")
        self.assertEqual((errors, previous), (["1.2.0: expected vX.Y.Z"], ""))
        git.assert_not_called()


if __name__ == "__main__":
    unittest.main()
