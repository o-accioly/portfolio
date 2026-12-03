#!/usr/bin/env python3
"""Deploy a release to Dokploy by image digest, and roll it back (stdlib only, runs on the CI runner).

    python scripts/deploy/dokploy.py read-digests [--compose-file docker-compose.yml]
    python scripts/deploy/dokploy.py set-digests --web sha256:<64 hex> --worker sha256:<64 hex>
    python scripts/deploy/dokploy.py deploy-and-wait --commit <40 hex> [--title vX.Y.Z]
    python scripts/deploy/dokploy.py rollback --web sha256:<64 hex> --worker sha256:<64 hex>

The production compose (`docker-compose.yml`) runs `ghcr.io/o-accioly/portfolio@${WEB_DIGEST}` and
`ghcr.io/o-accioly/portfolio-worker@${WORKER_DIGEST}`. A release changes only those two lines of the
compose environment in Dokploy, asks for a deploy, waits for the deployment to finish and then for
`$SITE_URL/health/` to report the released commit. `rollback` puts the previous digests back.

Environment: DOKPLOY_URL, DOKPLOY_COMPOSE_ID and DOKPLOY_API_KEY for every command; SITE_URL for the
two that wait for the health check. With GITHUB_OUTPUT set, `read-digests` also writes `web=` and
`worker=` there (step outputs).

The compose environment holds the application's secrets, so it is read and written but never printed,
and no API response body reaches the log: an error names the procedure and the HTTP status only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import OpenerDirector, Request, build_opener

# Cloudflare in front of Dokploy and of the site refuses the default Python user agent.
USER_AGENT = "portfolio-release/1.0 (+github-actions)"
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
DIGEST_KEYS = {"web": "WEB_DIGEST", "worker": "WORKER_DIGEST"}
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
MAX_BODY = 16 * 1024 * 1024
FAILED = frozenset({"error", "cancelled"})


class DeployError(Exception):
    """A failure that is safe to print: never carries a response body or a secret value."""


# ---------------------------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------------------------
def checked_url(value: str, name: str) -> str:
    """An https URL with no query or fragment (plain http only on loopback, for the tests)."""
    parts = urlsplit(value.strip())
    secure = parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in LOCAL_HOSTS)
    if not secure or not parts.hostname or parts.query or parts.fragment or parts.username:
        raise DeployError(f"{name} must be an https:// URL without credentials, query or fragment")
    return value.strip().rstrip("/")


@dataclass(frozen=True)
class Config:
    url: str
    compose_id: str
    api_key: str
    site_url: str = ""

    @classmethod
    def from_env(cls, env: Mapping[str, str], *, need_site: bool = False) -> Config:
        names = ["DOKPLOY_URL", "DOKPLOY_COMPOSE_ID", "DOKPLOY_API_KEY"] + (["SITE_URL"] if need_site else [])
        missing = [name for name in names if not env.get(name, "").strip()]
        if missing:
            raise DeployError(f"missing environment: {', '.join(missing)}")
        return cls(
            url=checked_url(env["DOKPLOY_URL"], "DOKPLOY_URL"),
            compose_id=env["DOKPLOY_COMPOSE_ID"].strip(),
            api_key=env["DOKPLOY_API_KEY"].strip(),
            site_url=checked_url(env["SITE_URL"], "SITE_URL") if need_site else "",
        )


# ---------------------------------------------------------------------------------------------
# The compose environment (a dotenv text): only the two digest lines ever change
# ---------------------------------------------------------------------------------------------
def _assignment(line: str) -> tuple[str, str] | None:
    match = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$", line)
    if not match:
        return None
    value = match[2].strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return match[1], value


def read_digests(env: str) -> dict[str, str]:
    """`{"web": ..., "worker": ...}` from the environment text; "" when absent or not a digest."""
    found = dict.fromkeys(DIGEST_KEYS, "")
    for line in env.splitlines():
        parsed = _assignment(line)
        for role, key in DIGEST_KEYS.items():
            if parsed and parsed[0] == key:
                found[role] = parsed[1] if DIGEST.match(parsed[1]) else ""
    return found


def replace_digests(env: str, digests: Mapping[str, str]) -> str:
    """The same text with WEB_DIGEST / WORKER_DIGEST set (appended when missing); nothing else moves."""
    for role, digest in digests.items():
        if not DIGEST.match(digest):
            raise DeployError(f"{role} digest must look like sha256:<64 hex>")
    values = {DIGEST_KEYS[role]: digest for role, digest in digests.items()}
    lines = env.split("\n") if env else []
    seen: set[str] = set()
    for index, line in enumerate(lines):
        parsed = _assignment(line)
        if parsed and parsed[0] in values:
            lines[index] = f"{parsed[0]}={values[parsed[0]]}"
            seen.add(parsed[0])
    missing = [f"{key}={value}" for key, value in values.items() if key not in seen]
    if missing:
        if lines and lines[-1] == "":
            lines[-1:] = [*missing, ""]
        else:
            lines.extend(missing)
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------------------------
def _unwrap(payload: Any) -> Any:
    """Dokploy's REST layer answers with the value; tRPC-style envelopes are unwrapped too."""
    if isinstance(payload, dict) and isinstance(payload.get("result"), dict):
        data = payload["result"].get("data", payload["result"])
        return data.get("json", data) if isinstance(data, dict) else data
    return payload


class Dokploy:
    def __init__(self, config: Config, opener: OpenerDirector | None = None, timeout: float = 30) -> None:
        self.config = config
        self.opener = opener or build_opener()
        self.timeout = timeout

    def _open(self, request: Request, label: str) -> bytes:
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                return response.read(MAX_BODY)
        except HTTPError as error:
            raise DeployError(f"{label}: HTTP {error.code}") from None
        except (URLError, TimeoutError, OSError) as error:
            raise DeployError(f"{label}: {type(getattr(error, 'reason', error)).__name__}") from None

    def call(self, method: str, procedure: str, *, query: dict[str, str] | None = None, body: Any = None) -> Any:
        url = f"{self.config.url}/api/{procedure}"
        if query:
            url += "?" + urlencode(query)
        request = Request(  # noqa: S310 - scheme checked by checked_url (https, or http on loopback)
            url,
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            headers={
                "x-api-key": self.config.api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        raw = self._open(request, procedure)
        if not raw.strip():
            return None
        try:
            return _unwrap(json.loads(raw))
        except ValueError:
            # A mutation may answer with plain text ("Deployment queued"): fine, nothing to read.
            return None

    def compose(self) -> dict[str, Any]:
        compose = self.call("GET", "compose.one", query={"composeId": self.config.compose_id})
        if not isinstance(compose, dict) or not isinstance(compose.get("env", ""), str | None):
            raise DeployError("compose.one: unexpected answer")
        return compose

    def save_env(self, env: str) -> None:
        self.call("POST", "compose.saveEnvironment", body={"composeId": self.config.compose_id, "env": env})

    def deploy(self, title: str, description: str) -> None:
        body = {"composeId": self.config.compose_id, "title": title, "description": description}
        self.call("POST", "compose.deploy", body=body)

    def deployments(self) -> list[dict[str, Any]]:
        found = self.call("GET", "deployment.allByCompose", query={"composeId": self.config.compose_id})
        if not isinstance(found, list):
            raise DeployError("deployment.allByCompose: unexpected answer")
        return [d for d in found if isinstance(d, dict)]

    def health(self) -> dict[str, Any]:
        request = Request(  # noqa: S310 - scheme checked by checked_url
            f"{self.config.site_url}/health/",
            headers={"User-Agent": USER_AGENT, "Accept": "application/json", "Cache-Control": "no-cache"},
        )
        try:
            payload = json.loads(self._open(request, "health"))
        except ValueError:
            return {}
        return payload if isinstance(payload, dict) else {}


# ---------------------------------------------------------------------------------------------
# Waiting
# ---------------------------------------------------------------------------------------------
def _deployment_key(deployment: Mapping[str, Any]) -> str:
    return str(deployment.get("deploymentId") or deployment.get("createdAt") or "")


@dataclass
class Waiter:
    interval: float = 10
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic

    def until(self, timeout: float, attempt: Callable[[], bool], what: str) -> None:
        deadline = self.clock() + timeout
        while True:
            if attempt():
                return
            if self.clock() >= deadline:
                raise DeployError(f"timed out after {timeout:.0f}s waiting for {what}")
            self.sleep(self.interval)


def wait_for_deployment(client: Dokploy, before: set[str], waiter: Waiter, timeout: float) -> None:
    """The deployment queued after `before` was taken must end `done`; `error`/`cancelled` fail."""
    last = [""]

    def finished() -> bool:
        new = [d for d in client.deployments() if _deployment_key(d) not in before]
        if not new:
            return False
        newest = max(new, key=lambda d: str(d.get("createdAt") or ""))
        status = str(newest.get("status") or "")
        if status != last[0]:
            print(f"deployment: {status or 'queued'}", flush=True)
            last[0] = status
        if status in FAILED:
            raise DeployError(f"Dokploy deployment ended '{status}' (see its log in Dokploy)")
        return status == "done"

    waiter.until(timeout, finished, "the Dokploy deployment")


def wait_for_health(client: Dokploy, commit: str, waiter: Waiter, timeout: float) -> None:
    """`/health/` must answer ok and, when `commit` is given, report that commit."""
    last = [""]

    def healthy() -> bool:
        try:
            payload = client.health()
        except DeployError as error:
            seen = str(error)
        else:
            serving = str(payload.get("commit") or "unknown")
            if payload.get("status") == "ok" and (not commit or serving == commit):
                print(f"health: ok, version {payload.get('version', '?')}, commit {serving}", flush=True)
                return True
            seen = f"status {payload.get('status', '?')}, commit {serving}"
        if seen != last[0]:
            print(f"health: {seen}; waiting for {commit or 'status ok'}", flush=True)
            last[0] = seen
        return False

    waiter.until(timeout, healthy, f"/health/ to report {commit or 'ok'}")


# ---------------------------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------------------------
def _write_outputs(values: Mapping[str, str]) -> None:
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as handle:
            handle.writelines(f"{key}={value}\n" for key, value in values.items())


def cmd_read_digests(client: Dokploy, args: argparse.Namespace) -> None:
    compose = client.compose()
    digests = read_digests(compose.get("env") or "")
    for role, digest in digests.items():
        print(f"current {DIGEST_KEYS[role]}: {digest or '(none: no rollback target)'}")
    _write_outputs(digests)
    if args.compose_file and compose.get("sourceType") == "raw":
        local = Path(args.compose_file).read_text(encoding="utf-8").strip()
        if str(compose.get("composeFile") or "").strip() != local:
            print(f"::warning::The compose file in Dokploy differs from {args.compose_file} of this release.")


def set_digests(client: Dokploy, digests: Mapping[str, str]) -> None:
    for role, digest in digests.items():
        if not DIGEST.match(digest):
            raise DeployError(f"{role} digest must look like sha256:<64 hex>")
    env = client.compose().get("env") or ""
    updated = replace_digests(env, digests)
    if updated != env:
        client.save_env(updated)
    for role, digest in digests.items():
        print(f"{DIGEST_KEYS[role]} = {digest}")


def deploy_and_wait(client: Dokploy, args: argparse.Namespace, commit: str) -> None:
    waiter = Waiter(interval=args.interval)
    before = {_deployment_key(d) for d in client.deployments()}
    client.deploy(args.title, args.description)
    print("deploy requested", flush=True)
    wait_for_deployment(client, before, waiter, args.deploy_timeout)
    wait_for_health(client, commit, waiter, args.health_timeout)


def _commit(value: str) -> str:
    value = value.strip().lower()
    if not COMMIT.match(value):
        raise argparse.ArgumentTypeError("expected a full 40-character commit hash")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    read = sub.add_parser("read-digests", help="print (and output) the digests Dokploy runs now")
    read.add_argument("--compose-file", help="warn when Dokploy's raw compose differs from this file")

    def digest_args(command: argparse.ArgumentParser) -> None:
        command.add_argument("--web", required=True, help="digest of ghcr.io/o-accioly/portfolio")
        command.add_argument("--worker", required=True, help="digest of ghcr.io/o-accioly/portfolio-worker")

    def wait_args(command: argparse.ArgumentParser, title: str) -> None:
        command.add_argument("--title", default=title)
        command.add_argument("--description", default="GitHub Actions: release workflow")
        command.add_argument("--deploy-timeout", type=float, default=900)
        command.add_argument("--health-timeout", type=float, default=600)
        command.add_argument("--interval", type=float, default=10)

    digest_args(sub.add_parser("set-digests", help="set WEB_DIGEST / WORKER_DIGEST in the compose env"))
    deploy = sub.add_parser("deploy-and-wait", help="deploy, then wait for done and for /health/")
    deploy.add_argument("--commit", required=True, type=_commit, help="the commit /health/ must report")
    wait_args(deploy, "Release")
    rollback = sub.add_parser("rollback", help="put previous digests back, deploy and wait for health")
    digest_args(rollback)
    rollback.add_argument("--commit", type=_commit, default=None, help="the commit to expect (optional)")
    wait_args(rollback, "Rollback")
    return parser


def main(argv: list[str] | None = None, opener: OpenerDirector | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = Config.from_env(os.environ, need_site=args.command in {"deploy-and-wait", "rollback"})
        client = Dokploy(config, opener)
        if args.command == "read-digests":
            cmd_read_digests(client, args)
        elif args.command == "set-digests":
            set_digests(client, {"web": args.web, "worker": args.worker})
        elif args.command == "deploy-and-wait":
            deploy_and_wait(client, args, args.commit or "")
        else:
            set_digests(client, {"web": args.web, "worker": args.worker})
            deploy_and_wait(client, args, args.commit or "")
    except DeployError as error:
        print(f"dokploy: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
