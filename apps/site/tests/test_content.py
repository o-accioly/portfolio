"""The three languages must say the same things: same keys, same placeholders."""

import re
from typing import Any

from django.test import SimpleTestCase

from apps.site.content import get_content

# English is the source; the others must mirror its structure and placeholders.
LANGUAGES = ("en", "pt-br", "es")
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def shape(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: shape(item) for key, item in value.items()}
    if isinstance(value, list):
        return [shape(item) for item in value]
    return type(value).__name__


def strings(value: Any, path: str = "") -> list[tuple[str, str]]:
    if isinstance(value, dict):
        return [pair for key, item in value.items() for pair in strings(item, f"{path}.{key}")]
    if isinstance(value, list):
        return [pair for index, item in enumerate(value) for pair in strings(item, f"{path}[{index}]")]
    return [(path, value)]


class ContentTests(SimpleTestCase):
    def test_every_language_has_the_same_structure(self) -> None:
        source = shape(get_content(LANGUAGES[0]))
        for language in LANGUAGES[1:]:
            with self.subTest(language=language):
                self.assertEqual(shape(get_content(language)), source)

    def test_placeholders_survive_translation(self) -> None:
        source = dict(strings(get_content(LANGUAGES[0])))
        for language in LANGUAGES[1:]:
            for path, text in strings(get_content(language)):
                with self.subTest(language=language, path=path):
                    self.assertEqual(sorted(PLACEHOLDER.findall(text)), sorted(PLACEHOLDER.findall(source[path])))

    def test_no_string_is_empty(self) -> None:
        for language in LANGUAGES:
            for path, text in strings(get_content(language)):
                with self.subTest(language=language, path=path):
                    self.assertTrue(text.strip())

    def test_unknown_language_falls_back_to_english(self) -> None:
        self.assertIs(get_content("de"), get_content("en"))
        self.assertIs(get_content("pt"), get_content("pt-br"))
