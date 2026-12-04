# Regra — Entrega: PR e release

**O gate é o CI online** (`.github/workflows/ci.yml`, runners do GitHub): lint, formato, fragmento,
bandit, pip-audit, guarda do diff, migrações, `check --deploy`, suíte no Postgres e imagem com Trivy.
`scripts/ci/local_ci.sh` roda as mesmas etapas localmente; antes do push roda o pré-voo
(`--preflight`: lint, changelog, secrets, migrations) e os testes do app tocado. Verde local não
substitui verde online. Não re-rode job verde.

**Um comando por entrega:**
- `/pr` — guardas, pré-voo, `check_diff.py`, fragmento, commit, `/audit`, push, PR `--base main` com o
  corpo padrão e o CI acompanhado (`gh pr checks --watch`). Não mergeia sem pedido do autor.
- `/release` — fragmentos no `CHANGELOG.md`, versão nova, PR de release, tag `vX.Y.Z`, guarda
  (`scripts/ci/release_guard.py`) e o workflow `release.yml`, que implanta no Dokploy e espera `/health/`.
  **Não existe deploy sem release.**

`/pr` e `/audit` vencem os equivalentes de plugin; `/code-review` não substitui `/audit`.

## O que toda entrega carrega

- **Fragmento** em `changelog.d/` quando muda o que o visitante vê, lê ou o que protege os dados dele
  (skill `towncrier-fragment`). `misc` só com justificativa no PR.
- **Revisão de segurança e de desempenho** em toda mudança de código (`security-reviewer` e
  `perf-analyzer` pelo `/audit`): o repositório é público (`rules/seguranca-repo-publico.md`).
- **Três idiomas** no texto novo, com `test_content` verde.
- **Tela tocada** vista em 1440 px e 390 px, claro e escuro (`rules/frontend.md`).
- **Exceção nova** no `scripts/ci/check_diff_allow.txt` citada no PR, com o motivo.

## Auto-fix: o que o agente corrige sozinho

Só o que não muda comportamento nem o que se vê: lint, formato, código morto, rename interno, `ARIA`,
`select_related` que preserva o resultado, teste que faltava — e o CRÍTICO no código da própria tarefa,
quando o fix não muda o que o visitante vê além do que foi pedido. O resto (lógica, layout, texto, código
que a tarefa não tocou) vira **lista para o autor decidir**.

## Quando o CI fica vermelho

Leia o log (`gh run view <id> --log-failed`), corrija a causa, rode local só a etapa
(`local_ci.sh --only <etapa>`), re-audite o que mudou, commit e push. Proibido mascarar: `|| true`,
`noqa`/`nosec` sem motivo, teste pulado, contagem de consultas afrouxada, entrada na allowlist para calar
achado real.

## Conflito no merge

Trivial (`changelog.d/`, imports, ordem de migração) se resolve; conflito de lógica para e vira pergunta.
