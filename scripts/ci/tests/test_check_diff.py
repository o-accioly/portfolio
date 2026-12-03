"""Tests for scripts/ci/check_diff.py (stdlib only).

    python -m unittest discover scripts/ci/tests

Fake secrets and documents are assembled at run time, so this file never carries one literally (the
guard, the pre-commit hooks and the agent hooks would all, rightly, refuse it).
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_diff
from check_diff import Change, Finding, scan

AWS_KEY = "AKIA" + "Q" * 16
PRIVATE_KEY = "-----BEGIN " + "RSA PRIVATE" + " KEY-----"
GITHUB_TOKEN = "ghp_" + "a1B2c3D4e5" * 4
RANDOM_TOKEN = "Zx9" + "Qw7Er5Ty3Ui1Op8As6Df4Gh2Jk0Lm"  # 32 chars, three classes, high entropy
CPF = ".".join(["529", "982", "247"]) + "-25"  # a checksum-valid number
CNPJ_OTHER = "11.222.333/" + "0001-81"
CNPJ_AUTHOR = "65.469.093/" + "0001-43"
PHONE_LOCAL = "(11) 9" + "1234-5678"
EMAIL = "maria.silva" + "@gmail.com"


def rules(path: str, *lines: str, added: bool = False) -> list[str]:
    change = Change(path, added_file=added, lines=list(enumerate(lines, start=1)))
    return [finding.rule for finding in scan([change])]


class SecretTests(unittest.TestCase):
    def test_provider_tokens_and_private_keys(self):
        self.assertIn("secret", rules("apps/core/x.py", f'KEY = "{AWS_KEY}"'))
        self.assertIn("secret", rules("README.md", PRIVATE_KEY))
        self.assertIn("secret", rules("scripts/deploy.sh", f"TOKEN_VALUE={GITHUB_TOKEN}"))

    def test_plain_password_outside_tests_only(self):
        line = 'password = "' + "hunter2hunter2" + '"'
        self.assertIn("secret", rules("apps/core/x.py", line))
        self.assertNotIn("secret", rules("apps/core/tests/test_x.py", line))

    def test_placeholders_pass(self):
        self.assertEqual(rules("apps/core/x.py", 'api_key = "<your-api-key-goes-here>"'), [])
        self.assertEqual(rules("apps/core/x.py", 'SECRET_KEY = env("DJANGO_SECRET_KEY")'), [])

    def test_dsn_with_password(self):
        self.assertIn("secret-dsn", rules("config/x.py", "DSN = 'postgres://app:" + "s3cr3tPw" + "@db.prod.net/app'"))
        self.assertNotIn("secret-dsn", rules("config/x.py", "postgres://app:app@127.0.0.1:5432/app"))
        self.assertNotIn("secret-dsn", rules("compose.yml", "postgres://app:${POSTGRES_PASSWORD}@db/app"))

    def test_env_files_and_yaml(self):
        self.assertIn("secret-env", rules("deploy/prod.env", "DJANGO_SECRET_KEY=" + "abc123def456"))
        self.assertIn("secret-env", rules("compose.yml", "      SENTRY_DSN: " + "https://k" + "@o1.ingest.io/1"))
        self.assertEqual(rules(".env.example", "DJANGO_SECRET_KEY=abc"), [])
        self.assertEqual(rules("compose.yml", "      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}"), [])

    def test_high_entropy_string(self):
        self.assertIn("secret-entropy", rules("apps/core/x.py", f'VALUE = "{RANDOM_TOKEN}"'))
        self.assertEqual(rules("apps/core/x.py", 'NAME = "a-perfectly-ordinary-sentence-of-words"'), [])

    def test_secret_text_never_rendered(self):
        finding = scan([Change("apps/x.py", lines=[(1, f'K = "{AWS_KEY}"')])])[0]
        self.assertNotIn(AWS_KEY, finding.render())


class ForbiddenFileTests(unittest.TestCase):
    def test_forbidden_paths(self):
        for path in (
            ".env",
            ".env.production",
            "db.sqlite3",
            "backup.sql",
            "prod.dump",
            "certs/site.pem",
            "deploy/site.key",
            ".venv/lib/x.py",
            "staticfiles/app.css",
            "media/upload.png",
            ".impeccable/review/home.png",
            "static/css/app.css",
            ".claude/settings.local.json",
        ):
            with self.subTest(path=path):
                self.assertEqual(rules(path, added=True), ["forbidden-file"])

    def test_examples_and_modified_files_pass(self):
        self.assertEqual(rules(".env.example", added=True), [])
        self.assertEqual(rules(".env.production.example", added=True), [])
        self.assertEqual(rules(".env"), [])  # only new files are judged by name

    def test_big_binary_outside_static(self):
        big = Change("docs/video.mp4", added_file=True, binary=True, size=2 * 1024 * 1024)
        self.assertEqual([f.rule for f in scan([big])], ["big-binary"])
        shot = Change("static/shots/x.webm", added_file=True, binary=True, size=2 * 1024 * 1024)
        self.assertEqual(scan([shot]), [])


class ProductCodeTests(unittest.TestCase):
    def test_python_leftovers(self):
        self.assertIn("debug-true", rules("config/settings/production.py", "DEBUG = True"))
        self.assertIn("allowed-hosts-star", rules("config/settings/base.py", 'ALLOWED_HOSTS = ["*"]'))
        self.assertIn("csrf-exempt", rules("apps/consent/views.py", "@csrf_exempt"))
        self.assertIn("debug-print", rules("apps/core/views.py", "    print(request)"))
        self.assertIn("breakpoint", rules("apps/core/tests/test_x.py", "breakpoint()"))
        self.assertIn("shell-true", rules("apps/core/x.py", "run(cmd, shell=True)"))
        self.assertIn("todo", rules("apps/core/x.py", "# TODO: later"))

    def test_scope(self):
        self.assertEqual(rules("scripts/capture.py", "print('saved')"), [])
        self.assertEqual(rules("apps/core/tests/test_x.py", "print('x')"), [])
        self.assertEqual(rules("docs/notes.md", "TODO: write"), [])

    def test_mark_safe_needs_a_reviewed_comment(self):
        self.assertIn("mark-safe", rules("apps/legal/selectors.py", "return mark_safe(html)"))
        self.assertNotIn("mark-safe", rules("apps/legal/selectors.py", "return mark_safe(html)  # nosec B308 - clean"))
        self.assertIn("mark-safe", rules("templates/legal/doc.html", "{{ body|safe }}"))
        self.assertNotIn("mark-safe", rules("templates/legal/doc.html", "{{ body|safe }} {# reviewed: nh3 #}"))

    def test_templates(self):
        self.assertIn("inline-script", rules("templates/base.html", "<script>go()</script>"))
        self.assertEqual(rules("templates/base.html", '<script nonce="{{ csp_nonce }}">go()</script>'), [])
        self.assertEqual(rules("templates/base.html", '<script type="module" src="/a.js"></script>'), [])
        self.assertEqual(rules("templates/base.html", '<script type="application/ld+json">{}</script>'), [])
        self.assertIn("inline-handler", rules("templates/base.html", '<button onclick="go()">'))
        self.assertIn("html-comment", rules("templates/base.html", "<!-- note -->"))
        self.assertIn("inline-style", rules("templates/a.html", '<div style="color: red">'))
        self.assertEqual(rules("templates/a.html", '<div style="--left: {{ x.left }}; --n: 2">'), [])

    def test_javascript(self):
        self.assertIn("console-log", rules("static/js/app.js", "console.log(state);"))
        self.assertIn("inner-html", rules("static/js/app.js", "el.innerHTML = html;"))

    def test_own_url(self):
        self.assertIn("own-url", rules("templates/a.html", '<a href="https://oacciolyfaz.com/pt-br/">'))
        self.assertIn("own-url", rules("apps/core/views.py", 'URL = "http://localhost:8000/x"'))
        self.assertEqual(rules("apps/projects/seed/projects.json", '"url": "https://oacciolyfaz.com"'), [])
        self.assertEqual(rules("apps/core/tests/test_x.py", 'URL = "http://localhost:8000/"'), [])
        self.assertEqual(rules("templates/a.html", '<a href="https://oacciolyfaz.com.evil.net/">'), [])


class PersonalDataTests(unittest.TestCase):
    def test_documents(self):
        self.assertIn("cpf", rules("apps/projects/seed/projects.json", f'"doc": "{CPF}"'))
        self.assertIn("cnpj", rules("README.md", f"CNPJ {CNPJ_OTHER}"))
        self.assertEqual(rules("README.md", f"CNPJ {CNPJ_AUTHOR}"), [])
        self.assertEqual(rules("README.md", "versão 123.456.789-00"), [])  # checksum-invalid

    def test_phones(self):
        self.assertIn("phone", rules("templates/a.html", f"Ligue {PHONE_LOCAL}"))
        self.assertIn("phone", rules("apps/x/seed/a.json", f'"whats": "+55 {PHONE_LOCAL[1:3]} {PHONE_LOCAL[5:]}"'))
        self.assertIn("phone", rules("README.md", "https://wa.me/" + "55" + "11912345678"))

    def test_emails(self):
        self.assertIn("email", rules("README.md", f"fale com {EMAIL}"))
        self.assertEqual(rules("README.md", "use qa@example.test e noreply@anthropic.com"), [])
        # GitHub's private commit address passes; a lookalike domain does not.
        self.assertEqual(rules("README.md", "by 123+someone@users.noreply.github.com"), [])
        lookalike = "someone" + "@" + "evilusers.noreply.github.com"  # assembled: keeps this file clean
        self.assertIn("email", rules("README.md", f"by {lookalike}"))
        self.assertEqual(rules("templates/a.html", '<img src="icon@2x.png">'), [])

    def test_personal_text_never_rendered(self):
        finding = scan([Change("README.md", lines=[(1, EMAIL)])])[0]
        self.assertNotIn("maria", finding.render())


class AllowlistTests(unittest.TestCase):
    def write(self, text: str) -> Path:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as handle:
            handle.write(text)
        self.addCleanup(Path(handle.name).unlink)
        return Path(handle.name)

    def test_entry_needs_a_reason(self):
        entries, errors = check_diff.load_allowlist(self.write("config/x.py:debug-true\n"))
        self.assertEqual(entries, [])
        self.assertEqual(len(errors), 1)

    def test_glob_rule_and_regex(self):
        entries, errors = check_diff.load_allowlist(
            self.write("# comment\nconfig/settings/dev*.py:debug-true  # dev only\nci.yml:secret-env:PG: x$  # ci\n")
        )
        self.assertEqual(errors, [])
        dev = Finding("config/settings/development.py", 3, "debug-true", "", "DEBUG = True")
        prod = Finding("config/settings/production.py", 3, "debug-true", "", "DEBUG = True")
        ci_ok = Finding("ci.yml", 1, "secret-env", "", "  PG: x")
        ci_other = Finding("ci.yml", 2, "secret-env", "", "  PG: y")
        kept = check_diff.filter_allowed([dev, prod, ci_ok, ci_other], entries)
        self.assertEqual(kept, [prod, ci_other])


class PatchTests(unittest.TestCase):
    def test_added_lines_and_numbers(self):
        patch = "\n".join(
            [
                "diff --git a/app.py b/app.py",
                "index 1..2 100644",
                "--- a/app.py",
                "+++ b/app.py",
                "@@ -3,0 +4,2 @@ def f():",
                "+first",
                "++++ a line that starts with plus signs",
                "@@ -10 +12 @@",
                "-old",
                "+new",
                "diff --git a/logo.png b/logo.png",
                "new file mode 100644",
                "Binary files /dev/null and b/logo.png differ",
            ]
        )
        changes = check_diff.parse_patch(patch)
        self.assertEqual(
            changes["app.py"].lines, [(4, "first"), (5, "+++ a line that starts with plus signs"), (12, "new")]
        )
        self.assertTrue(changes["logo.png"].binary)


class GitIntegrationTests(unittest.TestCase):
    """The real thing: a throwaway repository, staged files and a branch diff."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name)
        self.git("init", "-q", "-b", "main")
        (self.root / "README.md").write_text("hello\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "init")

    def git(self, *args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.test", *args],
            cwd=self.root,
            check=True,
            capture_output=True,
        )

    def run_main(self, *argv: str) -> tuple[int, str]:
        out = StringIO()
        with redirect_stdout(out), redirect_stderr(StringIO()):
            code = check_diff.main([*argv, "--allowlist", str(self.root / "none.txt")], root=self.root)
        return code, out.getvalue()

    def test_staged_and_branch(self):
        code, _ = self.run_main()
        self.assertEqual(code, 0)
        (self.root / "apps").mkdir()
        (self.root / "apps" / "views.py").write_text("x = 1\nprint(x)\n", encoding="utf-8")
        (self.root / ".env").write_text("A=1\n", encoding="utf-8")
        self.git("add", "-f", ".")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("apps/views.py:2: [debug-print]", out)
        self.assertIn(".env: [forbidden-file]", out)
        self.git("checkout", "-q", "-b", "feature")
        self.git("commit", "-q", "-m", "work")
        code, out = self.run_main("--base", "main")
        self.assertEqual(code, 1)
        self.assertIn("apps/views.py:2: [debug-print]", out)
        code, _ = self.run_main("--base", "HEAD")
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
