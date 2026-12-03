#!/usr/bin/env bash
# PreToolUse (Edit|Write|MultiEdit): bloqueia (exit 2) edição de arquivo que o agente não deve tocar.
#
# - `.env*` (menos os exemplos): segredo em texto plano, nunca versionado (regra 6 do CLAUDE.md).
# - `CHANGELOG.md`: gerado pelo towncrier na release; a nota nasce como fragmento em `changelog.d/`.
# - `.git/`: diretório interno do git.
# - `static/css/app.css`, `staticfiles/`, `.venv/`: gerados (Tailwind, collectstatic, pip).
set -uo pipefail

FILE_PATH="$(python3 -c "$(cat <<'PY'
import json, sys
try:
    print((json.load(sys.stdin).get("tool_input") or {}).get("file_path", ""))
except Exception:
    print("")
PY
)")"

[ -z "$FILE_PATH" ] && exit 0

# Com caminho relativo os globs `*/x` não casariam: normaliza para sempre começar com barra.
case "$FILE_PATH" in
  /*) ;;
  *) FILE_PATH="/$FILE_PATH" ;;
esac

# Exemplo de ambiente é documentação versionada (só nomes, sem valor) e pode ser editado.
case "$FILE_PATH" in
  *.env.example|*.env.sample|*.env.*.example|*.env.*.sample) exit 0 ;;
esac

deny() {
  echo "Bloqueado: '$FILE_PATH' é arquivo protegido ($1). Peça ao autor para editar, ou explique por que precisa e aguarde autorização." >&2
  exit 2
}

case "$FILE_PATH" in
  */.env|*/.env.*|*.env)              deny "segredo em texto plano, fora do git" ;;
  */CHANGELOG.md)                     deny "gerado pelo towncrier — escreva um fragmento em changelog.d/ (skill towncrier-fragment)" ;;
  */.git/*)                           deny "diretório interno do git" ;;
  */static/css/app.css)               deny "gerado por 'manage.py tailwind build' — edite theme/app.css" ;;
  */staticfiles/*|*/.venv/*)          deny "artefato gerado (collectstatic ou pip)" ;;
esac

exit 0
