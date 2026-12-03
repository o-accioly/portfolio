"""scripts/deploy/dokploy.py against a fake Dokploy (and a fake /health/) on loopback.

python -m unittest discover -s scripts/deploy/tests
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import secrets
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest import mock
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import dokploy

# Random per run: the "never printed" assertions then cannot pass by coincidence.
API_KEY = secrets.token_hex(16)
COMPOSE_ID = "compose-test-id"
APP_SECRET = "app-secret-value-that-must-never-be-printed"
OLD_WEB = "sha256:" + "a" * 64
OLD_WORKER = "sha256:" + "b" * 64
NEW_WEB = "sha256:" + "c" * 64
NEW_WORKER = "sha256:" + "d" * 64
OLD_COMMIT = "1" * 40
NEW_COMMIT = "2" * 40
ENV = f"DJANGO_SECRET_KEY={APP_SECRET}\nWEB_DIGEST={OLD_WEB}\nPOSTGRES_PASSWORD={APP_SECRET}\nWORKER_DIGEST={OLD_WORKER}\n"


class FakeState:
    def __init__(self) -> None:
        self.env = ENV
        self.source_type = "raw"
        self.compose_file = "services: {}\n"
        self.deployments: list[dict[str, Any]] = [
            {"deploymentId": "old", "status": "done", "createdAt": "2026-12-01T10:00:00.000Z"}
        ]
        # Statuses the next deployment goes through, one per poll of deployment.allByCompose.
        self.next_statuses = ["running", "done"]
        self.commit = OLD_COMMIT
        self.serving_after_deploy = NEW_COMMIT
        self.health_failures = 0
        self.fail: dict[str, int] = {}
        self.requests: list[tuple[str, str, dict[str, str], Any]] = []
        self.deploy_count = 0


class Handler(BaseHTTPRequestHandler):
    server: Any

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send(self, code: int, payload: Any, *, raw: bytes | None = None) -> None:
        body = raw if raw is not None else json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle(self, method: str) -> None:
        state: FakeState = self.server.state
        parts = urlsplit(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length)) if length else None
        state.requests.append((method, parts.path, dict(self.headers), body))
        if parts.path == "/health/":
            if state.health_failures:
                state.health_failures -= 1
                return self._send(502, None, raw=b"bad gateway")
            return self._send(200, {"status": "ok", "version": "1.2.0", "commit": state.commit})
        if self.headers.get("x-api-key") != API_KEY:
            return self._send(401, {"message": f"unauthorized, env was {APP_SECRET}"})
        procedure = parts.path.removeprefix("/api/")
        if state.fail.get(procedure):
            return self._send(state.fail[procedure], {"message": f"boom {APP_SECRET}"})
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if procedure == "compose.one" and method == "GET":
            assert query == {"composeId": COMPOSE_ID}
            return self._send(
                200,
                {
                    "composeId": COMPOSE_ID,
                    "env": state.env,
                    "sourceType": state.source_type,
                    "composeFile": state.compose_file,
                },
            )
        if procedure == "compose.saveEnvironment" and method == "POST":
            assert body["composeId"] == COMPOSE_ID
            state.env = body["env"]
            return self._send(200, {"composeId": COMPOSE_ID, "env": state.env})
        if procedure == "compose.deploy" and method == "POST":
            assert body["composeId"] == COMPOSE_ID
            state.deploy_count += 1
            state.pending = list(state.next_statuses)
            state.deploy_id = f"new-{state.deploy_count}"
            return self._send(200, None, raw=b"Deployment queued")
        if procedure == "deployment.allByCompose" and method == "GET":
            pending = getattr(state, "pending", None)
            if pending:
                status = pending.pop(0)
                state.deployments = [d for d in state.deployments if d["deploymentId"] != state.deploy_id]
                state.deployments.insert(
                    0,
                    {
                        "deploymentId": state.deploy_id,
                        "status": status,
                        "createdAt": f"2026-12-03T10:00:0{state.deploy_count}.000Z",
                    },
                )
                if status == "done":
                    state.commit = state.serving_after_deploy
            return self._send(200, state.deployments)
        return self._send(404, {"message": "not found"})

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")


class DokployTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.state = self.state = FakeState()
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        base = f"http://127.0.0.1:{self.server.server_port}"
        self.output = Path(tempfile.mkdtemp()) / "github_output"
        self.output.touch()
        env = {
            "DOKPLOY_URL": base,
            "DOKPLOY_COMPOSE_ID": COMPOSE_ID,
            "DOKPLOY_API_KEY": API_KEY,
            "SITE_URL": base,
            "GITHUB_OUTPUT": str(self.output),
        }
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = dokploy.main(list(argv))
        text = out.getvalue()
        self.assertNotIn(APP_SECRET, text)
        self.assertNotIn(API_KEY, text)
        return code, text

    def fast(self, *extra: str) -> list[str]:
        return ["--interval", "0", "--deploy-timeout", "5", "--health-timeout", "5", *extra]


class EnvTextTests(unittest.TestCase):
    def test_replace_keeps_every_other_line(self) -> None:
        updated = dokploy.replace_digests(ENV, {"web": NEW_WEB, "worker": NEW_WORKER})
        self.assertEqual(
            updated,
            f"DJANGO_SECRET_KEY={APP_SECRET}\nWEB_DIGEST={NEW_WEB}\nPOSTGRES_PASSWORD={APP_SECRET}\nWORKER_DIGEST={NEW_WORKER}\n",
        )

    def test_missing_keys_are_appended(self) -> None:
        self.assertEqual(
            dokploy.replace_digests("A=1\n", {"web": NEW_WEB, "worker": NEW_WORKER}),
            f"A=1\nWEB_DIGEST={NEW_WEB}\nWORKER_DIGEST={NEW_WORKER}\n",
        )
        self.assertEqual(dokploy.replace_digests("", {"web": NEW_WEB}), f"WEB_DIGEST={NEW_WEB}")

    def test_export_quotes_and_lookalikes(self) -> None:
        env = f'export WEB_DIGEST="{OLD_WEB}"\nOLD_WEB_DIGEST=keep\nWEB_DIGESTS=keep\n'
        self.assertEqual(dokploy.read_digests(env), {"web": OLD_WEB, "worker": ""})
        updated = dokploy.replace_digests(env, {"web": NEW_WEB})
        self.assertEqual(updated, f"WEB_DIGEST={NEW_WEB}\nOLD_WEB_DIGEST=keep\nWEB_DIGESTS=keep\n")

    def test_a_value_that_is_not_a_digest_is_no_rollback_target(self) -> None:
        self.assertEqual(dokploy.read_digests("WEB_DIGEST=latest\n")["web"], "")

    def test_invalid_digest_is_refused(self) -> None:
        for bad in ("sha256:abc", f"{NEW_WEB}\nDJANGO_DEBUG=1", "latest", NEW_WEB.upper()):
            with self.subTest(bad=bad), self.assertRaises(dokploy.DeployError):
                dokploy.replace_digests(ENV, {"web": bad})


class ConfigTests(unittest.TestCase):
    def test_missing_variables_are_named_not_valued(self) -> None:
        with self.assertRaisesRegex(dokploy.DeployError, "DOKPLOY_API_KEY, SITE_URL"):
            dokploy.Config.from_env(
                {"DOKPLOY_URL": "https://d.example.test", "DOKPLOY_COMPOSE_ID": "x"}, need_site=True
            )

    def test_only_https_or_loopback(self) -> None:
        for url in (
            "http://d.example.test",
            "file:///etc/passwd",
            "https://user@d.example.test",
            "https://d.test/?x=1",
        ):
            with self.subTest(url=url), self.assertRaises(dokploy.DeployError):
                dokploy.checked_url(url, "DOKPLOY_URL")
        self.assertEqual(dokploy.checked_url("https://d.example.test/", "X"), "https://d.example.test")


class ReadDigestsTests(DokployTestCase):
    def test_outputs_current_digests(self) -> None:
        code, text = self.run_cli("read-digests")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.output.read_text(), f"web={OLD_WEB}\nworker={OLD_WORKER}\n")
        method, path, headers, _ = self.state.requests[0]
        self.assertEqual((method, path), ("GET", "/api/compose.one"))
        self.assertEqual(headers["User-Agent"], dokploy.USER_AGENT)

    def test_warns_when_the_raw_compose_drifted(self) -> None:
        local = Path(tempfile.mkdtemp()) / "docker-compose.yml"
        local.write_text("services: {}\n")
        self.assertNotIn("::warning::", self.run_cli("read-digests", "--compose-file", str(local))[1])
        local.write_text("services:\n  web: {}\n")
        self.assertIn("::warning::", self.run_cli("read-digests", "--compose-file", str(local))[1])

    def test_api_error_prints_status_not_body(self) -> None:
        self.state.fail["compose.one"] = 500
        code, text = self.run_cli("read-digests")
        self.assertEqual(code, 1)
        self.assertIn("compose.one: HTTP 500", text)

    def test_wrong_key(self) -> None:
        os.environ["DOKPLOY_API_KEY"] = "wrong"
        code, text = self.run_cli("read-digests")
        self.assertEqual(code, 1)
        self.assertIn("HTTP 401", text)


class SetDigestsTests(DokployTestCase):
    def test_only_the_digest_lines_change(self) -> None:
        code, text = self.run_cli("set-digests", "--web", NEW_WEB, "--worker", NEW_WORKER)
        self.assertEqual(code, 0, text)
        self.assertEqual(self.state.env, ENV.replace(OLD_WEB, NEW_WEB).replace(OLD_WORKER, NEW_WORKER))
        saves = [r for r in self.state.requests if r[1] == "/api/compose.saveEnvironment"]
        self.assertEqual(len(saves), 1)

    def test_bad_digest_never_reaches_the_api(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            dokploy.main(["set-digests", "--web", NEW_WEB])
        code, _ = self.run_cli("set-digests", "--web", f"{NEW_WEB}\nX=1", "--worker", NEW_WORKER)
        self.assertEqual(code, 1)
        self.assertEqual(self.state.requests, [])
        self.assertEqual(self.state.env, ENV)


class DeployTests(DokployTestCase):
    def test_deploys_and_waits_for_the_new_commit(self) -> None:
        self.state.health_failures = 2
        code, text = self.run_cli("deploy-and-wait", "--commit", NEW_COMMIT, "--title", "v1.2.0", *self.fast())
        self.assertEqual(code, 0, text)
        self.assertIn(f"commit {NEW_COMMIT}", text)
        deploys = [r for r in self.state.requests if r[1] == "/api/compose.deploy"]
        self.assertEqual(len(deploys), 1)
        self.assertEqual(deploys[0][3]["title"], "v1.2.0")
        health = [r for r in self.state.requests if r[1] == "/health/"]
        self.assertNotIn("x-api-key", {k.lower() for k in health[0][2]})

    def test_a_failed_deployment_fails(self) -> None:
        self.state.next_statuses = ["running", "error"]
        code, text = self.run_cli("deploy-and-wait", "--commit", NEW_COMMIT, *self.fast())
        self.assertEqual(code, 1)
        self.assertIn("ended 'error'", text)
        self.assertFalse([r for r in self.state.requests if r[1] == "/health/"])

    def test_old_commit_still_serving_times_out(self) -> None:
        self.state.serving_after_deploy = OLD_COMMIT
        code, text = self.run_cli(
            "deploy-and-wait", "--commit", NEW_COMMIT, "--interval", "0.01", "--health-timeout", "0.2"
        )
        self.assertEqual(code, 1)
        self.assertIn("timed out", text)

    def test_deployment_that_never_appears_times_out(self) -> None:
        self.state.next_statuses = []
        code, text = self.run_cli(
            "deploy-and-wait", "--commit", NEW_COMMIT, "--interval", "0.01", "--deploy-timeout", "0.2"
        )
        self.assertEqual(code, 1)
        self.assertIn("Dokploy deployment", text)

    def test_commit_must_be_a_full_hash(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            dokploy.main(["deploy-and-wait", "--commit", "abc123"])

    def test_rollback_restores_digests_and_waits_for_health(self) -> None:
        self.state.env = ENV.replace(OLD_WEB, NEW_WEB).replace(OLD_WORKER, NEW_WORKER)
        self.state.serving_after_deploy = OLD_COMMIT
        code, text = self.run_cli("rollback", "--web", OLD_WEB, "--worker", OLD_WORKER, *self.fast())
        self.assertEqual(code, 0, text)
        self.assertEqual(self.state.env, ENV)
        self.assertEqual(self.state.deploy_count, 1)


if __name__ == "__main__":
    unittest.main()
