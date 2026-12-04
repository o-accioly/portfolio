#!/usr/bin/env python3
"""Guard against what must never reach this public repository (stdlib only).

    python scripts/ci/check_diff.py                       # staged changes (pre-commit, /pr)
    python scripts/ci/check_diff.py --base origin/main    # the branch: origin/main...HEAD (CI)
    python scripts/ci/check_diff.py --all                 # every tracked file (audit of the tree)

The repository is public: anyone reads it hunting for a credential, a client's data or a weak spot.
This guard reads only the ADDED lines of the diff (and the list of added files), so an old finding
never blocks an unrelated change. Each finding prints as `path:line: [rule] message` and the exit
code is 1. Secret and personal-data findings never echo the matched text (CI logs are public too).

Rule families:
- secrets: provider tokens, private keys, passwords and keys in plain text, DSNs with a password,
  dotenv/YAML secrets with a value, high-entropy quoted strings;
- forbidden files: `.env*` (except examples), databases and dumps, keys and certificates, virtualenvs,
  collected static, media uploads, review captures, the generated stylesheet, big binaries outside
  `static/`;
- hard-coded values and leftovers in product code (`apps/`, `config/`, `templates/`, `static/js/`,
  `theme/`): the site's own URL or localhost, `DEBUG = True`, `ALLOWED_HOSTS = ["*"]`, `csrf_exempt`,
  unreviewed `mark_safe`/`|safe`, `print(`, `breakpoint()`/pdb, `console.log(`, TODO/FIXME, inline
  `<script>` without nonce, inline event handlers, HTML comments, `style=""` that is not a CSS custom
  property, `innerHTML`, `shell=True`, `verify=False`;
- third-party personal data in any text: CPF, CNPJ (except the author's company), phone numbers and
  e-mail addresses that are not placeholders.

Exceptions live in `scripts/ci/check_diff_allow.txt`, one per line, each with a reason:

    <path glob>:<rule>[:<regex searched in the line>]  # why this is fine
"""

from __future__ import annotations

import argparse
import fnmatch
import math
import os
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
ALLOW_FILE = Path(__file__).with_name("check_diff_allow.txt")
# The site's own domains: links to it belong in SITE_URL, never in code. Extra ones via environment.
OWN_DOMAINS = tuple(
    d.strip().lower() for d in os.environ.get("CHECK_DIFF_OWN_DOMAINS", "oacciolyfaz.com").split(",") if d.strip()
)
# The author's own company is public record and appears on the site on purpose.
AUTHOR_CNPJ = "65469093000143"
BIG_BINARY_BYTES = 512 * 1024

SENSITIVE_RULES = frozenset({"secret", "cpf", "cnpj", "phone", "email"})


# ---------------------------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------------------------
@dataclass
class Change:
    """One file of the diff: its new path, whether it is new, and the lines it adds."""

    path: str
    added_file: bool = False
    binary: bool = False
    size: int | None = None
    lines: list[tuple[int, str]] = field(default_factory=list)


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str
    message: str
    text: str = ""

    def render(self) -> str:
        where = f"{self.path}:{self.line}" if self.line else self.path
        head = f"{where}: [{self.rule}] {self.message}"
        if self.text and self.rule.split("-")[0] not in SENSITIVE_RULES:
            snippet = self.text.strip()
            head += f"\n    > {snippet[:140]}{'…' if len(snippet) > 140 else ''}"
        return head


@dataclass(frozen=True)
class Allow:
    glob: str
    rule: str
    pattern: re.Pattern[str] | None
    reason: str

    def covers(self, finding: Finding) -> bool:
        if not fnmatch.fnmatchcase(finding.path, self.glob):
            return False
        if self.rule not in ("*", finding.rule):
            return False
        return self.pattern is None or bool(self.pattern.search(finding.text))


# ---------------------------------------------------------------------------------------------
# Path classes
# ---------------------------------------------------------------------------------------------
def parts(path: str) -> tuple[str, ...]:
    return PurePosixPath(path).parts


def is_test(path: str) -> bool:
    name = PurePosixPath(path).name
    return "tests" in parts(path) or name.startswith("test_") or name == "conftest.py"


def is_product(path: str) -> bool:
    """Code that ships: the place where hard-coded values and leftovers matter."""
    return path.startswith(("apps/", "config/", "templates/", "static/js/", "theme/"))


def is_template(path: str) -> bool:
    return path.startswith("templates/") or (path.startswith("apps/") and "templates" in parts(path))


def is_data_json(path: str) -> bool:
    """Seed and legal content: versioned data whose URLs are facts, not configuration."""
    return path.endswith(".json") and ("seed" in parts(path) or path.startswith("apps/legal/"))


def suffix(path: str) -> str:
    return PurePosixPath(path).suffix.lower()


# ---------------------------------------------------------------------------------------------
# Forbidden files
# ---------------------------------------------------------------------------------------------
ENV_EXAMPLE = re.compile(r"(^|/)(\.env(\.[\w-]+)?\.(example|sample)|[\w-]+\.env\.(example|sample))$")
FORBIDDEN_FILES: tuple[tuple[str, str], ...] = (
    (r"(^|/)\.env(\.[\w.-]+)?$|(^|/)[\w-]+\.env$", "environment file with real values (commit .env.example only)"),
    (r"\.(sqlite3?|db)$", "database file"),
    (r"\.(sql|sql\.gz|dump|pgdump|bak)$", "database dump or backup"),
    (r"\.(pem|key|p12|pfx|jks|ppk|crt|cer)$|(^|/)id_(rsa|dsa|ecdsa|ed25519)(\.pub)?$", "key or certificate"),
    (r"(^|/)(\.venv|venv|env|node_modules|__pycache__)/|\.py[co]$", "environment or build artefact"),
    (r"^staticfiles/|^media/|(^|/)htmlcov/|(^|/)\.coverage$", "collected static, uploads or coverage output"),
    (r"^\.impeccable/(review|decision)/|^\.impeccable/config\.local\.json$", "local design-review capture"),
    (r"^\.claude/settings\.local\.json$", "local agent settings (personal permissions and paths)"),
    (r"^static/css/(app|backstage)\.css$", "generated stylesheet (built by `manage.py tailwind build`)"),
    (r"^\.django_tailwind_cli/", "downloaded Tailwind binary"),
)
FORBIDDEN_RE = tuple((re.compile(pattern), why) for pattern, why in FORBIDDEN_FILES)


def check_file(change: Change) -> Iterator[Finding]:
    if not change.added_file:
        return
    path = change.path
    if not ENV_EXAMPLE.search(path):
        for pattern, why in FORBIDDEN_RE:
            if pattern.search(path):
                yield Finding(path, 0, "forbidden-file", why)
                break
    if change.binary and (change.size or 0) > BIG_BINARY_BYTES and not path.startswith("static/"):
        kib = (change.size or 0) // 1024
        yield Finding(path, 0, "big-binary", f"binary of {kib} KiB outside static/ (keep media in static/)")


# ---------------------------------------------------------------------------------------------
# Secrets
# ---------------------------------------------------------------------------------------------
PLACEHOLDER = re.compile(
    r"(?i)(change[_-]?me|troque|your[_-]|seu[_-]|exemplo|example|placeholder|dummy|fake|not-a-secret|"
    r"test-only|ci-only|xxx+|\*{3,}|\.\.\.|<[a-z_ -]+>|\$\{|\{\{|%\(|os\.environ|env\()"
)
# (regex, what it is, whether a test file may carry it)
SECRET_PATTERNS: tuple[tuple[str, str] | tuple[str, str, bool], ...] = (
    (r"sk_(live|test)_[A-Za-z0-9]{20,}", "payment gateway secret key"),
    (r"pk_live_[A-Za-z0-9]{20,}", "payment gateway live key"),
    (r"(?<![A-Z0-9])AKIA[0-9A-Z]{16}(?![A-Z0-9])", "AWS access key"),
    (r"(?i)aws_secret_access_key\s*[:=]\s*['\"]?[A-Za-z0-9/+=]{40}", "AWS secret"),
    (r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----", "private key"),
    (r"gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,}", "GitHub token"),
    (r"glpat-[A-Za-z0-9_-]{20,}", "GitLab token"),
    (r"xox[baprs]-[0-9A-Za-z-]{10,}", "Slack token"),
    (r"AIza[0-9A-Za-z_-]{35}", "Google API key"),
    (r"sk-(ant-|proj-)?[A-Za-z0-9_-]{32,}", "AI provider API key"),
    # A test user's password is the scenario of the test, not a credential.
    (r"(?i)(password|passwd|senha)\s*[:=]\s*['\"][^'\"\s]{8,}['\"]", "password in plain text", True),
    (
        r"(?i)(secret_key|api_key|api_token|access_token|auth_token|client_secret|private_key|webhook_secret)"
        r"\s*[:=]\s*['\"][^'\"\s]{16,}['\"]",
        "key or token in plain text",
    ),
)


class SecretPattern(NamedTuple):
    regex: re.Pattern[str]
    why: str
    allowed_in_tests: bool = False


SECRET_RE = tuple(SecretPattern(re.compile(spec[0]), *spec[1:]) for spec in SECRET_PATTERNS)
DSN = re.compile(r"\b[a-z][a-z0-9+.-]*://(?P<user>[^/\s:@'\"]+):(?P<password>[^@\s'\"/]+)@(?P<host>[^/\s:'\"?#]+)")
LOCAL_HOSTS = re.compile(r"^(localhost|127\.0\.0\.1|0\.0\.0\.0|\[?::1\]?|[\w-]+\.(test|example|invalid|localhost))$")
ENV_SECRET = re.compile(
    r"^\s*(?:export\s+|-\s+)?(?P<key>[A-Z][A-Z0-9_]*(?:SECRET|PASSWORD|PASSWD|TOKEN|API_KEY|PRIVATE_KEY|DSN)"
    r"[A-Z0-9_]*)\s*[:=]\s*(?P<value>[^\s#]+)"
)
QUOTED = re.compile(r"['\"]([A-Za-z0-9+/=_-]{32,})['\"]")
ENV_LIKE_SUFFIXES = {".env", ".sh", ".yml", ".yaml", ".toml", ".ini", ".cfg", ""}


def entropy(text: str) -> float:
    counts = {char: text.count(char) for char in set(text)}
    return -sum(n / len(text) * math.log2(n / len(text)) for n in counts.values())


def looks_random(token: str) -> bool:
    classes = sum(bool(re.search(p, token)) for p in (r"[a-z]", r"[A-Z]", r"\d"))
    return classes == 3 and entropy(token) >= 4.2


def check_secrets(path: str, number: int, text: str) -> Iterator[Finding]:
    placeholder = bool(PLACEHOLDER.search(text))
    for secret in SECRET_RE:
        if secret.regex.search(text) and not placeholder:
            if secret.allowed_in_tests and is_test(path):
                continue
            yield Finding(path, number, "secret", f"{secret.why}: read it from the environment", text)
            return
    for match in DSN.finditer(text):
        password, host = match["password"], match["host"]
        if PLACEHOLDER.search(password) or password.startswith("$") or LOCAL_HOSTS.match(host):
            continue
        yield Finding(path, number, "secret-dsn", "connection URL with a password: read it from the environment", text)
        return
    name = PurePosixPath(path).name
    if suffix(path) in ENV_LIKE_SUFFIXES or name.startswith(".env") or name == "Dockerfile":
        match = ENV_SECRET.match(text)
        if match and not ENV_EXAMPLE.search(path):
            value = match["value"].strip("'\"")
            if value and not value.startswith("$") and not PLACEHOLDER.search(value):
                yield Finding(
                    path, number, "secret-env", f"{match['key']} carries a value: leave it to the environment", text
                )
                return
    for match in QUOTED.finditer(text):
        if looks_random(match[1]) and not placeholder:
            yield Finding(
                path, number, "secret-entropy", "high-entropy string: a token? read it from the environment", text
            )
            return


# ---------------------------------------------------------------------------------------------
# Hard-coded values and leftovers in product code
# ---------------------------------------------------------------------------------------------
REVIEWED = re.compile(r"nosec|reviewed|revisado", re.I)
CODE_RULES: tuple[tuple[str, str, str, str], ...] = (
    # (rule, applies to: py|html|js|code|template, regex, message)
    ("debug-true", "py", r"^\s*DEBUG\s*=\s*True\b", "DEBUG = True: read it from the environment"),
    ("allowed-hosts-star", "py", r"ALLOWED_HOSTS\s*=\s*\[\s*['\"]\*['\"]", "ALLOWED_HOSTS accepts any host"),
    ("csrf-exempt", "py", r"\bcsrf_exempt\b", "csrf_exempt: protect the endpoint instead"),
    ("debug-print", "py", r"(?<![\w.])print\(", "print( left in product code: use logging or self.stdout"),
    (
        "breakpoint",
        "anypy",
        r"^\s*(breakpoint\(\)|i?pdb\.set_trace\(\)|import\s+i?pdb\b|from\s+i?pdb\s+import)",
        "debugger left in code",
    ),
    ("shell-true", "py", r"\bshell\s*=\s*True\b", "subprocess with shell=True"),
    ("insecure-tls", "py", r"\bverify\s*=\s*False\b", "TLS verification disabled"),
    (
        "console-log",
        "js",
        r"\bconsole\.(log|debug|trace)\(|^\s*debugger;?\s*$",
        "console output or debugger left in code",
    ),
    (
        "inner-html",
        "js",
        r"\.(innerHTML|outerHTML)\s*\+?=|\binsertAdjacentHTML\(|\bdocument\.write\(",
        "HTML built from a string: use textContent or DOM nodes",
    ),
    ("todo", "code", r"\b(TODO|FIXME)\b", "TODO/FIXME: finish it or open an issue"),
    ("html-comment", "html", r"<!--", "HTML comment reaches the visitor: use {# #} or {% comment %}"),
    (
        "inline-handler",
        "html",
        r"<[^>]*\son[a-z]{4,}\s*=\s*[\"'{]|^\s*on[a-z]{4,}\s*=\s*[\"']",
        "inline event handler: CSP blocks it, bind in a module",
    ),
)
CODE_RE = tuple((rule, scope, re.compile(pattern), message) for rule, scope, pattern, message in CODE_RULES)
MARK_SAFE_PY = re.compile(r"\bmark_safe\(|\bSafeString\(['\"f]")
MARK_SAFE_HTML = re.compile(r"\|\s*safe\b|\{%\s*autoescape\s+off\s*%\}")
SCRIPT_TAG = re.compile(r"<script\b(?P<attrs>[^>]*)>", re.I)
STYLE_ATTR = re.compile(r"\bstyle\s*=\s*\"(?P<css>[^\"]*)\"")
URL_DOMAINS = "|".join(re.escape(d) for d in OWN_DOMAINS) or r"(?!)"
OWN_URL = re.compile(
    rf"https?://(?:(?:[\w-]+\.)*(?:{URL_DOMAINS})|localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])(?![\w.-])", re.I
)


def applies(scope: str, path: str) -> bool:
    ext = suffix(path)
    if scope == "anypy":
        return ext == ".py"
    if not is_product(path) or is_test(path):
        return False
    if scope == "py":
        return ext == ".py" and "migrations" not in parts(path)
    if scope == "js":
        return ext in {".js", ".mjs"}
    if scope == "html":
        return ext == ".html" and is_template(path)
    return ext in {".py", ".html", ".txt", ".js", ".mjs", ".css", ".xml"}  # "code"


def check_code(path: str, number: int, text: str) -> Iterator[Finding]:
    for rule, scope, pattern, message in CODE_RE:
        if applies(scope, path) and pattern.search(text):
            yield Finding(path, number, rule, message, text)
    if applies("py", path) and MARK_SAFE_PY.search(text) and not REVIEWED.search(text):
        yield Finding(path, number, "mark-safe", "mark_safe without a `# nosec … reason` comment on the line", text)
    if applies("html", path):
        if MARK_SAFE_HTML.search(text) and not REVIEWED.search(text):
            yield Finding(path, number, "mark-safe", "|safe without a `{# reviewed: reason #}` on the line", text)
        for tag in SCRIPT_TAG.finditer(text):
            attrs = tag["attrs"].lower()
            data_block = re.search(r"type\s*=\s*[\"']application/(ld\+)?json", attrs)
            if "nonce=" not in attrs and "src=" not in attrs and not data_block:
                yield Finding(path, number, "inline-script", 'inline <script> without nonce="{{ csp_nonce }}"', text)
        for style in STYLE_ATTR.finditer(text):
            declarations = [d.strip() for d in style["css"].split(";") if d.strip()]
            if any(not d.startswith("--") for d in declarations):
                yield Finding(
                    path, number, "inline-style", 'style="" only carries server-computed custom properties (--x)', text
                )
                break
    if (
        (path.startswith("apps/") or is_template(path))
        and not is_test(path)
        and not is_data_json(path)
        and OWN_URL.search(text)
    ):
        yield Finding(path, number, "own-url", "absolute URL of this site or localhost: build it from SITE_URL", text)


# ---------------------------------------------------------------------------------------------
# Third-party personal data
# ---------------------------------------------------------------------------------------------
CPF_FORMATTED = re.compile(r"(?<![\d.])(\d{3})\.(\d{3})\.(\d{3})-(\d{2})(?![\d])")
CPF_KEYWORD = re.compile(r"(?i)\bcpf\D{0,6}(\d{11})(?!\d)")
CNPJ_FORMATTED = re.compile(r"(?<![\d.])(\d{2})\.(\d{3})\.(\d{3})/(\d{4})-(\d{2})(?!\d)")
CNPJ_KEYWORD = re.compile(r"(?i)\bcnpj\D{0,6}(\d{14})(?!\d)")
PHONE_PATTERNS = (
    re.compile(r"(?<![\w+])\+\d{1,3}[\s.-]?\(?\d{2,3}\)?[\s.-]?\d{4,5}[\s.-]?\d{4}(?!\d)"),
    re.compile(r"(?<![\d/])\(\d{2}\)\s?9?\d{4}[\s-]?\d{4}(?!\d)"),
    re.compile(r"(?<![\d/.-])\d{2}\s9\d{4}-\d{4}(?!\d)"),
    re.compile(r"\bwa\.me/\d{8,}|\btel:\+?\d{8,}|api\.whatsapp\.com/send\?phone=\d{8,}"),
)
EMAIL = re.compile(
    r"(?<![\w.+-])[A-Za-z0-9._%+-]+@(?P<domain>[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.(?P<tld>[A-Za-z]{2,}))\b"
)
FILE_TLDS = {"png", "jpg", "jpeg", "webp", "avif", "gif", "svg", "ico", "css", "js", "mjs", "json", "html", "txt"}
FILE_TLDS |= {"md", "py", "woff", "woff2", "ttf", "webm", "mp4", "pdf"}
PLACEHOLDER_DOMAINS = re.compile(r"(^|\.)(example\.(com|org|net)|example|test|invalid|localhost)$", re.I)
ALLOWED_EMAILS = {"noreply@anthropic.com", "git@github.com", "noreply@github.com"}


def valid_cpf(value: str) -> bool:
    digits = [int(c) for c in value]
    if len(digits) != 11 or len(set(digits)) == 1:
        return False
    for size in (9, 10):
        total = sum(d * w for d, w in zip(digits[:size], range(size + 1, 1, -1), strict=True))
        if (total * 10) % 11 % 10 != digits[size]:
            return False
    return True


def valid_cnpj(value: str) -> bool:
    digits = [int(c) for c in value]
    if len(digits) != 14 or len(set(digits)) == 1:
        return False
    for size in (12, 13):
        weights = list(range(size - 7, 1, -1)) + list(range(9, 1, -1))
        total = sum(d * w for d, w in zip(digits[:size], weights, strict=True))
        check = 0 if total % 11 < 2 else 11 - total % 11
        if check != digits[size]:
            return False
    return True


def check_personal(path: str, number: int, text: str) -> Iterator[Finding]:
    cpfs = ["".join(m.groups()) for m in CPF_FORMATTED.finditer(text)] + CPF_KEYWORD.findall(text)
    if any(valid_cpf(cpf) for cpf in cpfs):
        yield Finding(path, number, "cpf", "a valid CPF: no third-party document in a public repository", text)
    cnpjs = ["".join(m.groups()) for m in CNPJ_FORMATTED.finditer(text)] + CNPJ_KEYWORD.findall(text)
    if any(valid_cnpj(cnpj) and cnpj != AUTHOR_CNPJ for cnpj in cnpjs):
        yield Finding(path, number, "cnpj", "a CNPJ other than the author's company", text)
    if any(pattern.search(text) for pattern in PHONE_PATTERNS):
        yield Finding(path, number, "phone", "a phone number: no third-party contact in a public repository", text)
    for match in EMAIL.finditer(text):
        address = match[0].lower()
        domain, tld = match["domain"].lower(), match["tld"].lower()
        if tld in FILE_TLDS or PLACEHOLDER_DOMAINS.search(domain) or address in ALLOWED_EMAILS:
            continue
        # GitHub's private commit addresses: the exact domain or a subdomain, never a lookalike
        # such as "evilusers.noreply.github.com".
        if domain == "users.noreply.github.com" or domain.endswith(".users.noreply.github.com"):
            continue
        yield Finding(path, number, "email", "an e-mail address: use a placeholder or the CONTACT_EMAIL setting", text)
        break


# ---------------------------------------------------------------------------------------------
# Scan
# ---------------------------------------------------------------------------------------------
def scan(changes: Iterable[Change]) -> list[Finding]:
    findings: list[Finding] = []
    for change in changes:
        findings.extend(check_file(change))
        if change.binary:
            continue
        for number, text in change.lines:
            findings.extend(check_secrets(change.path, number, text))
            findings.extend(check_code(change.path, number, text))
            findings.extend(check_personal(change.path, number, text))
    return findings


def load_allowlist(path: Path = ALLOW_FILE) -> tuple[list[Allow], list[str]]:
    """Entries and the errors found reading them (an entry without a reason is an error)."""
    entries: list[Allow] = []
    errors: list[str] = []
    if not path.exists():
        return entries, errors
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        body, reason = [*re.split(r"\s+#\s*", line, maxsplit=1), ""][:2]
        reason = reason.strip()
        pieces = body.strip().split(":", 2)
        if len(pieces) < 2 or not reason:
            errors.append(f"{path.name}:{number}: use `<glob>:<rule>[:<regex>]  # reason`")
            continue
        glob, rule = pieces[0].strip(), pieces[1].strip()
        try:
            pattern = re.compile(pieces[2]) if len(pieces) == 3 and pieces[2] else None
        except re.error as error:
            errors.append(f"{path.name}:{number}: bad regex ({error})")
            continue
        entries.append(Allow(glob, rule, pattern, reason))
    return entries, errors


def filter_allowed(findings: list[Finding], allowlist: list[Allow]) -> list[Finding]:
    return [f for f in findings if not any(entry.covers(f) for entry in allowlist)]


# ---------------------------------------------------------------------------------------------
# Git
# ---------------------------------------------------------------------------------------------
def git(root: Path, *args: str) -> bytes:
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", *args],
        cwd=root,
        capture_output=True,
        check=True,
    ).stdout


HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def parse_patch(patch: str) -> dict[str, Change]:
    """Added lines of a `git diff -U0` patch, keyed by the new path."""
    changes: dict[str, Change] = {}
    current: Change | None = None
    in_header = False
    number = 0
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            in_header, current = True, None
            continue
        if in_header:
            if line.startswith("+++ "):
                target = line[4:].rstrip("\t")
                if target != "/dev/null":
                    path = target[2:] if target.startswith("b/") else target
                    current = changes.setdefault(path, Change(path))
            elif line.startswith("Binary files ") and line.endswith(" differ"):
                match = re.search(r" and (?:b/)?(.+) differ$", line)
                if match and match[1] != "/dev/null":
                    changes.setdefault(match[1], Change(match[1])).binary = True
            elif line.startswith("@@"):
                in_header = False
            if in_header:
                continue
        hunk = HUNK.match(line)
        if hunk:
            number = int(hunk[1])
            continue
        if current is None:
            continue
        if line.startswith("+"):
            current.lines.append((number, line[1:]))
            number += 1
        elif line.startswith(" "):
            number += 1
    return changes


def collect_diff(root: Path, range_args: list[str]) -> list[Change]:
    status = git(root, "diff", "--name-status", "-z", "-M", "--diff-filter=ACMR", *range_args).decode()
    tokens = [t for t in status.split("\0") if t]
    added: dict[str, bool] = {}
    index = 0
    while index < len(tokens):
        code = tokens[index]
        if code[0] in "RC":
            added[tokens[index + 2]] = True
            index += 3
        else:
            added[tokens[index + 1]] = code[0] == "A"
            index += 2
    patch = git(root, "diff", "-U0", "--no-color", "--no-ext-diff", "-M", "--diff-filter=ACMR", *range_args)
    changes = parse_patch(patch.decode("utf-8", errors="replace"))
    blob_ref = ":" if "--cached" in range_args else "HEAD:"
    result = []
    for path, is_new in added.items():
        change = changes.get(path) or Change(path)
        change.added_file = is_new
        if change.binary:
            try:
                change.size = int(git(root, "cat-file", "-s", f"{blob_ref}{path}").strip())
            except subprocess.CalledProcessError:
                change.size = None
        result.append(change)
    return result


def collect_all(root: Path) -> list[Change]:
    result = []
    for path in git(root, "ls-files", "-z").decode().split("\0"):
        file = root / path
        if not path or not file.is_file():
            continue
        data = file.read_bytes()
        binary = b"\0" in data[:8192]
        change = Change(path, added_file=True, binary=binary, size=len(data))
        if not binary:
            text = data.decode("utf-8", errors="replace")
            change.lines = list(enumerate(text.splitlines(), start=1))
        result.append(change)
    return result


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--base", help="check the branch against this ref (REF...HEAD)")
    mode.add_argument("--all", action="store_true", help="check every tracked file, every line")
    parser.add_argument("--allowlist", type=Path, default=ALLOW_FILE, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    allowlist, errors = load_allowlist(args.allowlist)
    for error in errors:
        print(f"check_diff: {error}", file=sys.stderr)
    try:
        if args.all:
            changes, label = collect_all(root), "tracked files"
        elif args.base:
            changes, label = collect_diff(root, [f"{args.base}...HEAD"]), f"{args.base}...HEAD"
        else:
            changes, label = collect_diff(root, ["--cached"]), "staged changes"
    except subprocess.CalledProcessError as error:
        print(f"check_diff: git failed: {error.stderr.decode(errors='replace').strip()}", file=sys.stderr)
        return 2

    findings = filter_allowed(scan(changes), allowlist)
    for finding in findings:
        print(finding.render())
    if findings:
        print(
            f"\ncheck_diff: {len(findings)} finding(s) in {label}. Fix them, or add a justified line to "
            f"{ALLOW_FILE.relative_to(ROOT)}.",
            file=sys.stderr,
        )
        return 1
    if errors:
        return 2
    print(f"check_diff: {label} clean ({len(changes)} file(s)).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
