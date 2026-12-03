"""Versioned content: every seed file is complete in three languages and round-trips exactly."""

import re

from django.apps import apps
from django.test import TestCase

from apps.core import seed

LANGUAGES = set(seed.LANGUAGES)
PLACEHOLDER = re.compile(r"\{(\w+)\}")


class SeedTests(TestCase):
    """Migrations `<app>.0002_seed` load these files into the test database too."""

    def test_every_translated_value_fills_the_three_languages(self) -> None:
        def walk(value, path):
            if isinstance(value, dict) and set(value) == LANGUAGES:
                source = value[seed.SOURCE_LANGUAGE]
                for language in LANGUAGES:
                    with self.subTest(path=path, language=language):
                        # Blank in English may stay blank (optional field); otherwise all three.
                        self.assertEqual(bool(value[language].strip()), bool(source.strip()))
                        self.assertEqual(set(PLACEHOLDER.findall(value[language])), set(PLACEHOLDER.findall(source)))
            elif isinstance(value, dict):
                for key, item in value.items():
                    walk(item, f"{path}.{key}")
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    walk(item, f"{path}[{index}]")

        for label in seed.SEED_APPS:
            walk(seed.read(seed.module(label).FILE), label)

    def test_export_round_trips(self) -> None:
        """`content_seed --export` writes exactly what the files hold: no edit gets lost or invented."""
        for label in seed.SEED_APPS:
            module = seed.module(label)
            with self.subTest(app=label):
                self.assertEqual(module.export(seed.getter(label, apps.get_model)), seed.read(module.FILE))

    def test_load_is_idempotent(self) -> None:
        for label in seed.SEED_APPS:
            module = seed.module(label)
            module.load(seed.getter(label, apps.get_model), seed.read(module.FILE))
        self.test_export_round_trips()
