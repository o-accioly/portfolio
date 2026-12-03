"""Template hygiene checks that the template engine itself won't catch."""

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

TEMPLATES = Path(settings.BASE_DIR) / "templates"
# `{# … #}` only works on one line; across lines Django prints it as page text.
OPEN_COMMENT = re.compile(r"\{#(?![^\n]*#\})")


class TemplateHygieneTests(SimpleTestCase):
    def test_single_line_comments_close_on_their_line(self) -> None:
        offenders = []
        for path in TEMPLATES.rglob("*.html"):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if OPEN_COMMENT.search(line):
                    offenders.append(f"{path.relative_to(TEMPLATES)}:{number}")
        self.assertEqual(offenders, [], "use {% comment %} … {% endcomment %} for multi-line comments")
