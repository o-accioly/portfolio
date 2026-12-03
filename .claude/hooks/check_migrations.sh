#!/usr/bin/env bash
# Stop: bloqueia UMA vez se sobrou migração pendente depois de mexer em models.
# Só paga o boot do Django se algum models.py foi tocado — senão custaria segundos em todo fim de turno.
set -uo pipefail

INPUT="$(cat)"
# Numa continuação de stop-hook o modelo já leu o motivo: libera.
active="$(printf '%s' "$INPUT" | python3 -c 'import sys,json
try: d=json.load(sys.stdin)
except Exception: d={}
print("1" if d.get("stop_hook_active") else "0")' 2>/dev/null)"
[ "$active" = "1" ] && exit 0

# A árvore da SESSÃO (a worktree), não a do CLAUDE_PROJECT_DIR.
CWD="$(printf '%s' "$INPUT" | python3 -c 'import sys,json
try: print(json.load(sys.stdin).get("cwd") or "")
except Exception: print("")' 2>/dev/null)"
PROJECT_DIR="$(git -C "${CWD:-$PWD}" rev-parse --show-toplevel 2>/dev/null)"
[ -n "$PROJECT_DIR" ] || exit 0
cd "$PROJECT_DIR" || exit 0

git status --porcelain 2>/dev/null | grep -qE '(models\.py|models/[^ ]+\.py)$' || exit 0

PY="$PROJECT_DIR/.venv/bin/python"
if [ ! -x "$PY" ]; then
  MAIN="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)"
  PY="${MAIN%/.git}/.venv/bin/python"
fi
[ -x "$PY" ] || exit 0

OUTPUT="$(DJANGO_SETTINGS_MODULE=config.settings.testing "$PY" manage.py makemigrations --check --dry-run 2>&1)"
CODE=$?

# Erro de ambiente (settings quebrado, import no meio de uma edição) não é "migração pendente".
case "$OUTPUT" in
  *Traceback*|*ImproperlyConfigured*) exit 0 ;;
esac

if [ "$CODE" -eq 1 ]; then
  DETAIL="$(printf '%s\n' "$OUTPUT" | grep -E 'Migrations for|^\s+[-+~]' | head -20)"
  MSG="Migração pendente depois de editar models: rode makemigrations antes de fechar a tarefa (skill model-conventions: nada destrutivo num deploy só).
$DETAIL"
  python3 -c 'import json,sys;print(json.dumps({"decision":"block","reason":sys.argv[1]},ensure_ascii=False))' "$MSG"
fi

exit 0
