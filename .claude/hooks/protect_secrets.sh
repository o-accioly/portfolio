#!/usr/bin/env bash
# PreToolUse (Edit|Write|MultiEdit): bloqueia (exit 2) escrita de conteúdo que parece SEGREDO REAL
# (chave de API, token, senha, chave privada, credencial em URL, `.env` com valor). Regra 6 do
# CLAUDE.md: segredo fica fora do repositório — e este repositório é público.
#
# As regras são as do `scripts/ci/check_diff.py` (família `secret*`), com a mesma allowlist
# (`scripts/ci/check_diff_allow.txt`): o que o hook barra é o que o commit barraria, só que antes.
# Sem o check_diff (checkout antigo), cai numa lista mínima embutida.
#
# Pula a documentação que fala DE segurança (markdown de `docs/`, `changelog.d/`, das skills,
# regras e agents do Claude, e os .md da raiz) e os `.env.example`.
set -uo pipefail

HOOK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export CHECK_DIFF_DIR="$HOOK_DIR/../../scripts/ci"

python3 -c "$(cat <<'PY'
import json
import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(0)

ti = data.get("tool_input") or {}
path = ti.get("file_path") or ""
chunks = [ti.get("content"), ti.get("new_string")]
for edit in ti.get("edits") or []:
    if isinstance(edit, dict):
        chunks.append(edit.get("new_string"))
content = "\n".join(c for c in chunks if isinstance(c, str))
if not path or not content.strip():
    sys.exit(0)

# Path relative to the repository that owns the file (the allowlist globs are repo-relative).
absolute = Path(path) if os.path.isabs(path) else Path(data.get("cwd") or ".") / path
try:
    top = subprocess.run(
        ["git", "-C", str(absolute.parent if absolute.parent.exists() else Path.cwd()), "rev-parse", "--show-toplevel"],
        capture_output=True, text=True, timeout=5, check=False,
    ).stdout.strip()
    rel = absolute.resolve().relative_to(Path(top).resolve()).as_posix() if top else absolute.name
except (OSError, ValueError, subprocess.SubprocessError):
    rel = absolute.name

parts = set(PurePosixPath(rel).parts)
name = PurePosixPath(rel).name
is_markdown = name.endswith(".md")
DOC_DIRS = {"docs", "changelog.d"}
CLAUDE_DOC_DIRS = {"skills", "rules", "agents"}
DOC_FILES = {"CLAUDE.md", "README.md", "DESIGN.md", "PRODUCT.md", "CHANGELOG.md"}
if (
    (parts & DOC_DIRS and is_markdown)
    or (".claude" in parts and parts & CLAUDE_DOC_DIRS and is_markdown)
    or name in DOC_FILES
    or re.search(r"\.env(\.[\w-]+)?\.(example|sample)$", name)
):
    sys.exit(0)

lines = list(enumerate(content.splitlines(), start=1))
findings = []
try:
    sys.path.insert(0, os.environ["CHECK_DIFF_DIR"])
    import check_diff  # the guard of the commit, same rules

    change = check_diff.Change(rel, lines=lines)
    found = [f for f in check_diff.scan([change]) if f.rule.startswith("secret")]
    allow, _ = check_diff.load_allowlist()
    findings = [(f.line, f.message) for f in check_diff.filter_allowed(found, allow)]
except Exception:
    PATTERNS = [
        (r"sk_(live|test)_[A-Za-z0-9]{20,}", "chave secreta de gateway"),
        (r"AKIA[0-9A-Z]{16}", "access key da AWS"),
        (r"BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY", "chave privada"),
        (r"gh[pousr]_[A-Za-z0-9]{36}", "token do GitHub"),
        (r"(?i)(password|passwd|senha)\s*[:=]\s*['\"][^'\"\s]{8,}['\"]", "senha em texto plano"),
        (r"(?i)(api_key|api_token|secret_key|access_token)\s*[:=]\s*['\"][^'\"\s]{16,}['\"]", "token em texto plano"),
        (r"://[^/\s:@]+:[^@\s$]{6,}@", "credencial embutida em URL"),
    ]
    placeholder = re.compile(r"(?i)(troque|change[_-]?me|your[_-]|exemplo|example|placeholder|xxx+|<[a-z_]+>|\$\{)")
    is_test = "tests" in parts or name.startswith("test_") or name == "conftest.py"
    for number, text in lines:
        for pattern, label in PATTERNS:
            if is_test and label == "senha em texto plano":
                continue
            if re.search(pattern, text) and not placeholder.search(text):
                findings.append((number, label))
                break

if findings:
    number, label = findings[0]
    print(
        f"Bloqueado: '{rel}' (linha {number} do trecho) contém {label}. O repositório é público: "
        "referencie por variável de ambiente (.env.example documenta o nome, sem valor). Se for falso "
        "positivo justificado, a exceção vai em scripts/ci/check_diff_allow.txt, com o motivo.",
        file=sys.stderr,
    )
    sys.exit(2)
PY
)"
exit $?
