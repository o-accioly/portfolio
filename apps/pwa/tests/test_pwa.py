"""The installable app: manifest, service worker, offline pages and the icons the browser asks for."""

from __future__ import annotations

import json
import shutil
import subprocess  # nosec B404 - runs node on a file of this repository, no user input
from pathlib import Path

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import translation

from apps.core.version import APP_VERSION
from apps.home.content import get_content
from apps.pwa.views import worker_config

SW_SOURCE = Path(settings.BASE_DIR) / "static" / "pwa" / "sw.js"
LANGUAGES = ("pt-br", "en", "es")


class ManifestTests(TestCase):
    def test_manifest_is_valid_json_with_the_members_install_needs(self) -> None:
        response = self.client.get("/manifest.webmanifest")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("application/manifest+json"))
        data = json.loads(response.content)
        for member in ("id", "name", "short_name", "start_url", "scope", "display", "icons", "theme_color"):
            self.assertIn(member, data)
        self.assertEqual(data["id"], "/")
        self.assertEqual(data["scope"], "/")
        self.assertEqual(data["start_url"], "/?source=pwa")
        self.assertEqual(data["display"], "standalone")
        self.assertEqual(data["lang"], "pt-BR")

    def test_icons_cover_any_and_maskable_and_exist(self) -> None:
        data = json.loads(self.client.get("/manifest.webmanifest").content)
        purposes = {(icon["sizes"], icon["purpose"]) for icon in data["icons"]}
        for size in ("192x192", "512x512"):
            self.assertIn((size, "any"), purposes)
            self.assertIn((size, "maskable"), purposes)
        for icon in data["icons"]:
            name = icon["src"].removeprefix(settings.STATIC_URL if settings.STATIC_URL.startswith("/") else "/static/")
            self.assertTrue((Path(settings.BASE_DIR) / "static" / name).is_file(), icon["src"])

    def test_shortcuts_reach_the_pages_in_the_visitors_language(self) -> None:
        data = json.loads(self.client.get("/manifest.webmanifest").content)
        urls = [shortcut["url"].split("?")[0] for shortcut in data["shortcuts"]]
        self.assertEqual(urls, ["/projects/", "/stack/", "/gabriel-accioly/"])
        response = self.client.get(urls[2], headers={"accept-language": "es"})
        self.assertRedirects(response, "/es/gabriel-accioly/", fetch_redirect_response=False)

    def test_screenshots_have_both_form_factors_when_present(self) -> None:
        data = json.loads(self.client.get("/manifest.webmanifest").content)
        forms = {shot["form_factor"] for shot in data["screenshots"]}
        self.assertTrue(forms in (set(), {"wide", "narrow"}), forms)

    def test_every_page_links_the_manifest_and_the_worker(self) -> None:
        html = self.client.get("/en/").content.decode()
        self.assertIn('<link rel="manifest" href="/manifest.webmanifest">', html)
        self.assertIn('data-pwa-worker="/sw.js"', html)
        self.assertIn('id="pwa-ui"', html)
        self.assertIn(get_content("en")["pwa"]["install"], html)


class ServiceWorkerTests(TestCase):
    def test_worker_is_served_from_the_root_with_its_headers(self) -> None:
        response = self.client.get("/sw.js")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/javascript"))
        self.assertEqual(response["Service-Worker-Allowed"], "/")
        self.assertIn("no-cache", response["Cache-Control"])
        body = response.content.decode()
        self.assertTrue(body.startswith("self.CONFIG = "))
        self.assertIn(APP_VERSION, body)

    def test_config_keeps_the_offline_pages_and_the_assets(self) -> None:
        config = worker_config()
        self.assertTrue(config["version"].startswith(f"{APP_VERSION}-"))
        self.assertEqual(set(config["offline"]), set(LANGUAGES))
        self.assertIn("/static/js/app.js", config["precache"])
        self.assertIn("/static/pwa/pwa.js", config["precache"])
        self.assertTrue(any(url.endswith(".woff2") for url in config["precache"]))
        self.assertNotIn("/static/pwa/sw.js", config["precache"])
        for path in ("/api/", "/ws/"):
            self.assertIn(path, config["never"])

    @override_settings(ADMIN_URL="secret-panel/")
    def test_config_does_not_reveal_the_admin_address(self) -> None:
        self.assertNotIn("secret-panel", self.client.get("/sw.js").content.decode())

    def test_root_icons_answer(self) -> None:
        for url, kind in (("/favicon.ico", "image/x-icon"), ("/apple-touch-icon.png", "image/png")):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], kind)
                response.close()


class OfflinePageTests(TestCase):
    def test_offline_page_renders_in_every_language(self) -> None:
        for language in LANGUAGES:
            with self.subTest(language=language):
                response = self.client.get(f"/offline/{language}/")
                self.assertEqual(response.status_code, 200)
                html = response.content.decode()
                self.assertIn(f'<html lang="{language}"', html)
                self.assertIn(get_content(language)["pwa"]["offline_title"], html)
                self.assertIn('name="robots" content="noindex"', html)
                with translation.override(language):
                    self.assertIn(f'href="/{language}/"', html)

    def test_unknown_language_is_a_404(self) -> None:
        self.assertEqual(self.client.get("/offline/de/").status_code, 404)


ROUTE_SCRIPT = """
global.self = { addEventListener() {}, location: { origin: "https://site.test" }, registration: {} };
const { route } = require(process.argv[1]);
const config = JSON.parse(process.argv[2]);
const cases = JSON.parse(process.argv[3]);
console.log(JSON.stringify(cases.map((c) => route(c[0], c[1], c[2], c[3], "https://site.test", config))));
"""


class RoutingTests(TestCase):
    """The worker's routing function, run in Node when it is installed (the CI image has it)."""

    def test_route_sends_each_request_to_the_right_strategy(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        config = worker_config()
        cases = [
            (["https://site.test/pt-br/", "navigate", "GET", "document"], "page"),
            (["https://site.test/en/projects/sabo/?x=1", "navigate", "GET", "document"], "page"),
            (["https://site.test/?source=pwa", "navigate", "GET", "document"], "navigate"),
            (["https://site.test/painel/", "navigate", "GET", "document"], "navigate"),
            (["https://site.test/api/consent/", "cors", "POST", ""], "pass"),
            (["https://site.test/api/analytics/", "cors", "GET", ""], "pass"),
            (["https://site.test/ws/presence/", "websocket", "GET", ""], "pass"),
            (["https://site.test/admin/", "navigate", "GET", "document"], "pass"),
            (["https://site.test/static/css/app.css", "no-cors", "GET", "style"], "static"),
            (["https://site.test/static/shots/x.mp4", "no-cors", "GET", "video"], "pass"),
            (["https://other.test/static/x.js", "cors", "GET", "script"], "pass"),
            (["https://site.test/llms.txt", "cors", "GET", ""], "pass"),
        ]
        result = subprocess.run(  # noqa: S603  # nosec B603
            [node, "-e", ROUTE_SCRIPT, str(SW_SOURCE), json.dumps(config), json.dumps([c for c, _ in cases])],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        self.assertEqual(json.loads(result.stdout), [expected for _, expected in cases])
