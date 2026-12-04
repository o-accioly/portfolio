#!/usr/bin/env bash
# The CI stages of `.github/workflows/ci.yml`, runnable on the author's machine before a push.
# `--help` prints the usage; these notes are for whoever edits the script.
#
# Keep the stages in step with ci.yml: same commands, same flags. The online CI stays the gate of a
# pull request; this script exists so a lint error or a missing release note costs a minute here
# instead of a red run online.
#
# Tools come from `.venv/bin` of this checkout (or of the main checkout, for a worktree without its
# own), and from PATH when neither exists (a CI runner). `.env` is read by Django itself, with
# `overwrite=False`, so every value exported below wins over it.
#
# Fail-fast on purpose: the first red stage stops the run and names the stage. No `|| true` anywhere:
# a stage that may fail for an environment reason checks for it first and says what to start.
set -euo pipefail

ALL_STAGES=(lint types changelog security-code security-deps secrets deploy-script lockfile migrations check-deploy tests)
# The pre-flight of /pr: cheap, no database, no network beyond git.
PREFLIGHT=lint,changelog,secrets,migrations

usage() {
  cat <<'TXT'
Portfólio — as etapas do CI (.github/workflows/ci.yml), rodadas localmente.

  scripts/ci/local_ci.sh                       todas as etapas, na ordem do CI
  scripts/ci/local_ci.sh --only lint,secrets   só as etapas listadas
  scripts/ci/local_ci.sh --preflight           o pré-voo do /pr (lint,changelog,secrets,migrations)
  scripts/ci/local_ci.sh --from tests          desta etapa até o fim
  scripts/ci/local_ci.sh --list                lista as etapas

Etapas: lint · types · changelog · security-code · security-deps · secrets · deploy-script · lockfile ·
        migrations · check-deploy · tests
Para no primeiro vermelho. A base da comparação é CI_BASE (padrão origin/main).
A etapa lockfile consulta o PyPI (pip-compile).
A etapa tests precisa do Postgres de docker-compose.dev.yml; TEST_DB_NAME isola rodadas paralelas
(o padrão já leva o nome da worktree).
TXT
  exit "${1:-0}"
}

stages=("${ALL_STAGES[@]}")
while [ $# -gt 0 ]; do
  case "$1" in
    --only)
      shift
      IFS=',' read -r -a stages <<<"${1:?--only exige a lista de etapas}"
      ;;
    --preflight) IFS=',' read -r -a stages <<<"$PREFLIGHT" ;;
    --from)
      shift
      from="${1:?--from exige o nome da etapa}"
      stages=()
      for candidate in "${ALL_STAGES[@]}"; do
        if [ "${#stages[@]}" -gt 0 ] || [ "$candidate" = "$from" ]; then
          stages+=("$candidate")
        fi
      done
      [ "${#stages[@]}" -gt 0 ] || { echo "etapa desconhecida em --from: $from (veja --list)" >&2; exit 2; }
      ;;
    --list) printf '%s\n' "${ALL_STAGES[@]}"; exit 0 ;;
    -h|--help) usage 0 ;;
    *) echo "argumento desconhecido: $1" >&2; usage 2 ;;
  esac
  shift
done
for stage in "${stages[@]}"; do
  case " ${ALL_STAGES[*]} " in
    *" $stage "*) ;;
    *) echo "etapa desconhecida: $stage (veja --list)" >&2; exit 2 ;;
  esac
done

ROOT="$(git rev-parse --show-toplevel)"
MAIN="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")"
cd "$ROOT"
if [ -x "$ROOT/.venv/bin/python" ]; then
  export PATH="$ROOT/.venv/bin:$PATH"
elif [ -x "$MAIN/.venv/bin/python" ]; then
  export PATH="$MAIN/.venv/bin:$PATH"
fi
PYTHON="$(command -v python || command -v python3)"
CI_BASE="${CI_BASE:-origin/main}"

# A base that exists and is not HEAD itself: on main (or with no remote) the branch checks are skipped.
has_base() {
  git rev-parse --verify --quiet "$CI_BASE^{commit}" >/dev/null &&
    [ "$(git rev-parse "$CI_BASE")" != "$(git rev-parse HEAD)" ]
}

stage_lint() {
  ruff check .
  ruff format --check .
}

stage_types() {
  mypy apps config
}

stage_changelog() {
  if has_base; then
    "$PYTHON" scripts/ci/changelog_lint.py --base "$CI_BASE"
  else
    "$PYTHON" scripts/ci/changelog_lint.py
  fi
}

stage_security_code() {
  bandit -c pyproject.toml -r apps config -q
}

stage_security_deps() {
  pip-audit --no-deps --disable-pip -r requirements/production.lock.txt --progress-spinner off
}

stage_secrets() {
  "$PYTHON" -m unittest discover -s scripts/ci/tests -q
  if has_base; then
    "$PYTHON" scripts/ci/check_diff.py --base "$CI_BASE"
  fi
  if ! git diff --cached --quiet; then
    "$PYTHON" scripts/ci/check_diff.py
  fi
}

stage_deploy_script() {
  "$PYTHON" -m unittest discover -s scripts/deploy/tests -q
}

stage_lockfile() {
  bash scripts/ci/check_lock.sh
}

stage_migrations() {
  DJANGO_SETTINGS_MODULE=config.settings.testing "$PYTHON" manage.py makemigrations --check --dry-run
}

stage_check_deploy() {
  DJANGO_SETTINGS_MODULE=config.settings.production \
    DJANGO_SECRET_KEY="local-ci-only-$$-not-a-real-secret-value-0123456789abcdef" \
    DJANGO_ALLOWED_HOSTS=example.test \
    DJANGO_CSRF_TRUSTED_ORIGINS=https://example.test \
    BACKSTAGE_TOTP_KEYS="$("$PYTHON" -c 'import secrets; print(secrets.token_urlsafe(32))')" \
    DJANGO_SECURE_SSL_REDIRECT=1 \
    DJANGO_HSTS_SECONDS=31536000 \
    "$PYTHON" manage.py check --deploy --fail-level WARNING
}

stage_tests() {
  # Fail with the real reason when the database is down, not with a traceback from deep in Django.
  if ! "$PYTHON" - <<'PY'
import os, socket, sys
from pathlib import Path
from urllib.parse import urlsplit

url = os.environ.get("DATABASE_URL", "")
env_file = Path(".env")
if not url and env_file.exists():
    for line in env_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("DATABASE_URL="):
            url = line.split("=", 1)[1].strip()
parts = urlsplit(url or "postgres://localhost:5442/portfolio")
try:
    socket.create_connection((parts.hostname or "localhost", parts.port or 5432), timeout=2).close()
except OSError:
    sys.exit(1)
PY
  then
    echo "Postgres fora do ar: docker compose -f docker-compose.dev.yml up -d" >&2
    return 1
  fi
  local slug
  slug="$(basename "$ROOT" | tr -c 'a-zA-Z0-9\n' '_' | tr 'A-Z' 'a-z')"
  export TEST_DB_NAME="${TEST_DB_NAME:-test_portfolio_${slug:0:40}}"
  "$PYTHON" manage.py tailwind build
  DJANGO_SETTINGS_MODULE=config.settings.testing "$PYTHON" manage.py test apps --parallel auto
}

started=$SECONDS
for stage in "${stages[@]}"; do
  printf '\n\033[1m▶ %s\033[0m\n' "$stage"
  t0=$SECONDS
  # Bash ignores `set -e` inside a function called as a condition (`if ! stage`), so a stage with
  # two commands would only report the last one. A subshell outside any condition keeps errexit.
  set +e
  ( set -e; "stage_${stage//-/_}" )
  code=$?
  set -e
  if [ "$code" -ne 0 ]; then
    printf '\n\033[31m✗ %s falhou\033[0m (%ss). Corrija e retome: scripts/ci/local_ci.sh --from %s\n' \
      "$stage" "$((SECONDS - t0))" "$stage" >&2
    exit 1
  fi
  printf '\033[32m✓ %s\033[0m (%ss)\n' "$stage" "$((SECONDS - t0))"
done
printf '\n\033[32mCI local verde\033[0m: %s (%ss)\n' "${stages[*]}" "$((SECONDS - started))"
