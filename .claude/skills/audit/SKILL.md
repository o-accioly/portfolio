---
name: audit
description: 'Auditoria pré-PR do portfólio (repositório público): guarda estática do diff (check_diff.py), painel escalonado pelo path — security-reviewer e perf-analyzer em toda mudança de código, revisão impeccable quando há template, CSS ou JS — filtro de confiança e veredito único BLOQUEAR / RESSALVAS / APROVADO. Use em "audita", `/audit` ou como gate do /pr.'
allowed-tools: Bash, Read, Grep, Glob, Edit, Agent
---

# /audit — auditoria pré-PR, escalonada pelo diff

Objetivo: passar o diff pela guarda estática e pelo **menor painel que o cobre**, fechando num veredito
único. No `/pr` roda depois do commit e antes do push; também roda sozinho. Repositório público: segurança
e desempenho são revisados em **toda** mudança de código, não por amostragem.

## 1. O diff

```bash
cd "$(git rev-parse --show-toplevel)"
git fetch origin main --quiet || echo "AVISO: fetch falhou (conta gh?) — a base pode estar velha"
FILES="$( { git diff --name-only origin/main...HEAD; git diff --name-only HEAD; git ls-files --others --exclude-standard; } | sort -u )"
printf '%s\n' "$FILES"
```
O terceiro comando traz arquivo **não rastreado**, que nenhum `git diff` mostra: leia-o inteiro.

## 2. Guarda estática (inline)

```bash
python scripts/ci/check_diff.py --base origin/main    # commitado
python scripts/ci/check_diff.py                        # staged, se houver
```
Cada achado é CRÍTICO (segredo, dado pessoal, arquivo proibido) ou ATENÇÃO (resto) e entra no veredito.
Depois, à mão, o que nenhuma ferramenta pega:

- **Identificador em português** em linha adicionada de `.py`/`.js` (texto visível é exceção).
- **Texto visível novo** fora de `content/` ou faltando em `en`/`es`.
- **Fato sem fonte** (número, cargo, cliente, tecnologia) — regra 2 do `CLAUDE.md`.
- **Dependência nova** em `requirements/`: duplica uma existente? Mantida? Faixa de versão fechada?
- **Print ou vídeo novo** em `static/shots/`: é página pública ou ambiente de demonstração? Nenhum dado real.

Lint, formato, bandit, pip-audit e migrações são do pré-voo e do CI (`scripts/ci/local_ci.sh`), não daqui.

## 3. Painel — o menor que cobre o diff

| Nível | O diff… | Agents |
|---|---|---|
| **N0** | só toca `changelog.d/`, `.claude/`, `*.md`, testes (`tests/`, `test_*.py`) | nenhum: o passo 2 basta |
| **N1** | toca qualquer outro arquivo (código, config, workflow, Dockerfile, seed) | `security-reviewer` + `perf-analyzer` |
| **N2** | além disso, toca `templates/`, `theme/`, `static/js/` ou imagem em `static/` | N1 + revisão de interface |

Revisão de interface: a skill `impeccable` em modo crítica/auditoria sobre as telas tocadas (ou o agent
`impeccable-finish-reviewer` com o contrato de `.impeccable/surfaces/`), mais o checklist de
`rules/frontend.md`. Se ela já rodou sobre este mesmo conteúdo, **reuse o laudo**.

Dispare os agents do nível **na mesma mensagem**. A cada um passe só o foco e o comando de diff
(`git diff origin/main...HEAD`, `git status --short`), nunca a justificativa de quem escreveu. Agent do
projeto criado nesta worktree e ainda não mergeado não resolve pelo nome: mande um `general-purpose` ler
`.claude/agents/<nome>.md` e seguir o que está lá (`rules/subagents.md`).

## 4. Veredito

Deduplique por `arquivo:linha`. **Filtro de confiança:** entra no veredito o que tem **≥ 80**; abaixo vai
para "baixa confiança", que não bloqueia. Exceção: CRÍTICO de segredo, dado pessoal, permissão do backstage
ou CSP entra com qualquer nota, marcado como suspeita. Achado sem nota conta como 79.

- **BLOQUEAR** — há ≥ 1 CRÍTICO (segredo, dado de terceiro, view sem permissão, IDOR, open redirect, XSS,
  CSP afrouxada, N+1 em página pública, página quente que volta a consultar o banco).
- **RESSALVAS** — só ATENÇÃO/SUGESTÃO.
- **APROVADO** — nada relevante.

```
VEREDITO: BLOQUEAR | RESSALVAS | APROVADO
NÍVEL: N0 | N1 | N2 (agents que rodaram)
CRÍTICOS:
  - arquivo:linha — regra — fix mínimo — confiança
ATENÇÃO:
  - ...
BAIXA CONFIANÇA (não bloqueia): ...
```

## 5. Corrigir e re-auditar (máx. 2 passadas)

Corrige-se sem perguntar o que `rules/entrega-pr-release.md` > Auto-fix permite. Fix que muda o que o
visitante vê, ou achado em código que a tarefa não tocou, vira **lista para o autor decidir**. Depois de
corrigir: commit, re-rode só os agents dos arquivos mexidos. Pare em APROVADO/RESSALVAS ou depois de duas
passadas, reportando o que sobrou.

## Gotchas

- Auditor roda em contexto fresco e vê só o diff e as regras: contexto demais enviesa.
- BLOQUEAR aborta o `/pr`.
- No app desktop o agent roda em background: encerre o turno e espere a notificação; não refaça a revisão
  inline.
- `/code-review` e revisores de plugin não substituem este gate.
