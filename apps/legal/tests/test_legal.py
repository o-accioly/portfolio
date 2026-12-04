import json
import re

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import translation

from apps.core.seed import getter
from apps.legal import seed
from apps.legal.models import LegalDocument, LegalSection
from apps.legal.sanitize import clean_html
from apps.profile.selectors import profile

LANGUAGES = ("pt-br", "en", "es")
KINDS = ("terms", "privacy", "cookies")
JSONLD = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.S)


class LegalPageTests(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def get(self, kind: str, language: str):
        with translation.override(language):
            return self.client.get(reverse(f"legal:{kind}"))

    def test_every_page_renders_in_every_language_with_one_h1_and_json_ld(self) -> None:
        for kind in KINDS:
            for language in LANGUAGES:
                with self.subTest(kind=kind, language=language):
                    response = self.get(kind, language)
                    self.assertEqual(response.status_code, 200)
                    html = response.content.decode()
                    self.assertEqual(html.count("<h1"), 1)
                    self.assertIn(f'lang="{language}"', html)
                    document = LegalDocument.objects.get(kind=kind)
                    with translation.override(language):
                        self.assertIn(document.title, html)
                    blocks = JSONLD.findall(html)
                    self.assertEqual(len(blocks), 1)
                    graph = json.loads(blocks[0])["@graph"]
                    types = {node["@type"] for node in graph}
                    self.assertTrue({"WebPage", "BreadcrumbList", "Person", "Organization"} <= types)
                    page = next(node for node in graph if node["@type"] == "WebPage")
                    self.assertEqual(page["version"], document.version)

    def test_placeholders_are_filled_from_the_profile(self) -> None:
        html = self.get("privacy", "pt-br").content.decode()
        self.assertNotIn("[[", html)
        author = profile()
        self.assertIn(author.company_cnpj, html)
        self.assertIn(author.company_legal_name, html)

    def test_table_of_contents_links_every_section(self) -> None:
        html = self.get("privacy", "en").content.decode()
        for section in LegalSection.objects.filter(document__kind="privacy"):
            self.assertIn(f'href="#{section.anchor}"', html)
            self.assertIn(f'id="{section.anchor}"', html)

    def test_cookie_page_lists_every_storage_key_and_the_choice_form(self) -> None:
        html = self.get("cookies", "pt-br").content.decode()
        for name in ("studio-consent", "studio-light", "studio-visit", "csrftoken", "sessionid"):
            self.assertIn(name, html)
        self.assertIn('id="consent-analytics-page"', html)
        self.assertIn('action="/api/consent/"', html)

    def test_unpublished_document_is_not_found(self) -> None:
        LegalDocument.objects.filter(kind="terms").update(is_published=False)
        cache.clear()
        self.assertEqual(self.get("terms", "pt-br").status_code, 404)

    def test_admin_edit_shows_on_the_next_request(self) -> None:
        self.get("terms", "pt-br")  # warm the cache
        section = LegalSection.objects.filter(document__kind="terms").first()
        section.heading_pt_br = "Título revisado"
        section.save()
        self.assertContains(self.get("terms", "pt-br"), "Título revisado")

    def test_footer_links_to_the_three_documents_and_the_choices(self) -> None:
        with translation.override("en"):
            html = self.client.get(reverse("home:index")).content.decode()
        for kind in KINDS:
            with translation.override("en"):
                self.assertIn(f'href="{reverse(f"legal:{kind}")}"', html)
        self.assertIn("data-consent-open", html)


class SanitiseTests(TestCase):
    def test_scripts_handlers_and_javascript_urls_are_stripped(self) -> None:
        dirty = (
            '<p onclick="steal()">Olá <script>alert(1)</script><a href="javascript:alert(1)">x</a>'
            '<a href="https://example.com">ok</a><img src=x onerror=alert(1)><style>p{}</style></p>'
        )
        clean = clean_html(dirty)
        for bad in ("<script", "onclick", "javascript:", "<img", "onerror", "<style"):
            self.assertNotIn(bad, clean)
        self.assertIn('href="https://example.com"', clean)
        self.assertIn("Olá", clean)

    def test_section_save_sanitises_every_language(self) -> None:
        document = LegalDocument.objects.get(kind="terms")
        section = LegalSection(document=document, anchor="teste", heading="Teste")
        section.body_pt_br = "<p>a<script>x()</script></p>"
        section.body_en = '<p onmouseover="x()">b</p>'
        section.body_es = '<a href="javascript:x()">c</a>'
        section.save()
        section.refresh_from_db()
        self.assertEqual(section.body_pt_br, "<p>a</p>")
        self.assertEqual(section.body_en, "<p>b</p>")
        self.assertNotIn("javascript", section.body_es)


class LegalAdminTests(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_superuser("admin", "admin@example.test", "a-long-test-password")
        self.client.force_login(self.user)

    def test_changelist_query_count_does_not_grow_with_rows(self) -> None:
        url = reverse("admin:legal_legaldocument_changelist")
        with CaptureQueriesContext(connection) as few:
            self.assertEqual(self.client.get(url).status_code, 200)
        for index in range(5):
            LegalSection.objects.create(
                document=LegalDocument.objects.get(kind="terms"), anchor=f"extra-{index}", heading="x", body="<p>x</p>"
            )
        with CaptureQueriesContext(connection) as many:
            self.client.get(url)
        self.assertEqual(len(few), len(many))

    def test_change_form_loads(self) -> None:
        document = LegalDocument.objects.get(kind="privacy")
        response = self.client.get(reverse("admin:legal_legaldocument_change", args=[document.pk]))
        self.assertEqual(response.status_code, 200)


class SeedTests(TestCase):
    def test_load_keeps_every_language_whatever_language_is_active(self) -> None:
        def by_language(stem: str) -> dict[str, str]:
            return {"en": f"{stem} en", "pt-br": f"{stem} pt", "es": f"{stem} es"}

        data = {
            "documents": [
                {
                    "kind": "terms",
                    "version": "9",
                    "effective_date": "2026-01-01",
                    "title": by_language("Title"),
                    "summary": by_language("Summary"),
                    "sections": [
                        {
                            "anchor": "seed-test",
                            "heading": by_language("Heading"),
                            "body": {"en": "<p>en</p>", "pt-br": "<p>pt<script>x()</script></p>", "es": "<p>es</p>"},
                        }
                    ],
                }
            ]
        }
        # The bare modeltranslation field writes to the active language's column: loading under
        # pt-BR must not overwrite the Portuguese text with the English one.
        with translation.override("pt-br"):
            seed.load(getter("legal", apps.get_model), data)
        document = LegalDocument.objects.get(kind="terms")
        self.assertEqual(
            (document.title_en, document.title_pt_br, document.title_es), ("Title en", "Title pt", "Title es")
        )
        section = document.sections.get(anchor="seed-test")
        self.assertEqual(section.heading_pt_br, "Heading pt")
        self.assertEqual(section.body_pt_br, "<p>pt</p>")
