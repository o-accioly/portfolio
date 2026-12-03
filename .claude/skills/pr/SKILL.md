---
name: pr
description: 'Entrega num comando, para a main do repositório público: conta git certa, pré-voo local (scripts/ci/local_ci.sh), guarda do diff (check_diff.py), fragmento towncrier, commit convencional, /audit, push, PR base main com corpo padrão e CI acompanhado até o fim. Não mergeia sem pedido. Use para abrir PR, "manda pra revisão", finalizar a tarefa ou `/pr`.'
allowed-tools: Bash, Read, Grep, Glob, Edit, Agent
---

# /pr — guardas → pré-voo → check_diff → fragmento → commit → audit → push → PR → CI

Objetivo: levar a tarefa pronta da worktree até um PR verde em `main`, **sem furar nenhum gate**. Chamar
`/pr` é o pedido do autor para commitar e empurrar (regra 4 do checklist do `CLAUDE.md`); **mergear não
está incluído**: só com pedido explícito.

O repositório é público e é a vitrine do autor: tudo que entra é lido por quem procura falha. Por isso o
diff passa por segurança e desempenho em toda entrega (`rules/seguranca-repo-publico.md`).

## Fatos (não reinventar)

- Repositório `o-accioly/portfolio`, conta `gh` **`o-accioly`**. Outra conta ativa dá `Repository not found`.
- Tronco único: **`main`**. PR sempre `--base main`. Release é tag `vX.Y.Z` em `main` (skill `release`).
- O gate é o CI online (`.github/workflows/ci.yml`, runners do GitHub). `scripts/ci/local_ci.sh` roda as
  mesmas etapas localmente; o pré-voo só evita gastar uma rodada online num erro barato.
- Commit convencional em pt-BR (`feat: …`, `fix(deploy): …`, `chore(ci): …`, `docs: …`), terminando com a
  linha `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Procedimento (pare no primeiro gate vermelho)

### 0. Guardas
```bash
cd "$(git rev-parse --show-toplevel)"
git branch --show-current              # branch da tarefa, nunca main
gh auth switch --user o-accioly 2>/dev/null; gh auth setup-git 2>/dev/null
gh api repos/o-accioly/portfolio --jq .full_name >/dev/null || { echo "PARE: conta gh errada"; exit 1; }
git fetch origin main --quiet
git status --short                     # o que é da tarefa? Mudança alheia fica fora do commit
```

### 1. Pré-voo local (cerca de um minuto)
```bash
scripts/ci/local_ci.sh --preflight     # lint, changelog, secrets, migrations
```
Vermelho de ruff: `ruff check --fix .` e `ruff format .` pelo `.venv`, **antes** do commit. Tocou
`requirements/`? Some `--only security-deps`. Tocou `config/settings/`? Some `check-deploy`. Rode também os
testes do app tocado (`DJANGO_SETTINGS_MODULE=config.settings.testing .venv/bin/python manage.py test
apps.<app>`); a suíte inteira roda no CI.

### 2. Guarda do diff
```bash
git add <arquivos-da-tarefa>           # nunca `git add -A` às cegas: a worktree pode ter trabalho alheio
python scripts/ci/check_diff.py        # o que está staged
```
Segredo, arquivo proibido, dado pessoal de terceiro, URL do próprio site, `print(`, `|safe` sem revisão,
`<script>` sem nonce… Corrija. Falso positivo **justificado** vai para `scripts/ci/check_diff_allow.txt` com
o motivo, e o motivo aparece no corpo do PR.

### 3. Fragmento towncrier
A etapa `changelog` do pré-voo reprova branch que muda `apps/`, `templates/`, `static/`, `theme/` ou
`config/` sem `changelog.d/<slug>.<tipo>.md`. Escreva pela skill `towncrier-fragment` e repita o passo 1.
Mudança visível escondida em `misc` é o erro que a catraca não pega: se for `misc` mesmo, justifique em uma
linha no PR.

### 4. Commit
```bash
git add changelog.d/<slug>.<tipo>.md
git commit -F- <<'MSG'
feat(area): descrição curta no presente

Por que a mudança existe, em uma ou duas frases.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
MSG
```

### 5. Auditoria — `/audit`
Rode a skill `audit` sobre o que foi commitado. **BLOQUEAR** ⇒ corrija os CRÍTICOS da própria tarefa, novo
commit, re-audite só o que mudou. Não abra PR com CRÍTICO aberto. RESSALVAS/APROVADO ⇒ siga.

### 6. Push e PR
```bash
python scripts/ci/check_diff.py --base origin/main   # a branch inteira, como o CI vai ver
git push -u origin "$(git branch --show-current)"
gh pr create --base main --title "<o título do commit>" --body-file - <<'BODY'
## O quê
<a mudança, em linguagem de produto>

## Por quê
<o problema ou o pedido do autor>

## Como testar
- <passo a passo: página, idioma, tema, largura; comandos>

## Segurança e desempenho
- Veredito do /audit: <APROVADO | RESSALVAS: …>
- <permissão, CSP, dados pessoais, consultas por página, cache, peso de imagem — o que se aplica>
- Exceções novas no check_diff_allow.txt: <nenhuma | linha + motivo>

## Notas de versão
<texto do fragmento> (`<tipo>`) <ou: misc — justificativa>

🤖 Generated with [Claude Code](https://claude.com/claude-code)
BODY
```
`--fill` não serve: perde a seção de segurança e a justificativa de `misc`.

### 7. Acompanhar o CI
```bash
gh pr checks --watch --fail-fast --interval 30     # em background; nunca em pipe
```
Vermelho: `gh run view <id> --log-failed`, corrija na raiz, rode local só a etapa (`local_ci.sh --only
<etapa>`), commit, re-audite o que mudou, push. Não re-rode job verde nem mascare gate (`|| true`, `noqa`
sem motivo, entrada nova na allowlist para calar achado real).

### 8. Reportar
Número e link do PR, veredito do `/audit`, CI do último commit, fragmento criado, exceções novas. Lembre que
o merge é do autor (ou peça a ele) e que **deploy só por `/release`**.

## Gotchas

- Mudança que não é da tarefa (de outra sessão na mesma worktree) não entra no commit nem é descartada.
- `Repository not found` em push: conta errada, rode o passo 0.
- `check_diff` só lê linha adicionada: arquivo não rastreado precisa de `git add` para ser visto.
