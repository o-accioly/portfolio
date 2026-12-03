---
name: release
description: 'Corta versão do portfólio: junta os fragmentos no CHANGELOG.md, sobe a versão no pyproject.toml, leva o commit de release à main por PR com CI verde, cria a tag vX.Y.Z, passa a guarda (apps.core.release_guard) e dispara o workflow Release, que faz o deploy no Dokploy e espera /health/. Todo deploy passa por aqui. Use para "lançar versão", "subir pra produção" ou `/release`.'
allowed-tools: Bash, Read, Grep, Glob
---

# /release — versão nova, tag e deploy

Objetivo: transformar os fragmentos acumulados em `changelog.d/` numa versão publicada pela tag `vX.Y.Z`
em `main`. **Não existe deploy sem release.** Chamar `/release` é o pedido do autor para commitar, empurrar,
taggear e implantar a versão preparada; mergear o PR de release continua sendo do autor, a menos que ele
peça.

## Fatos (não reinventar)

- **Versão = `[project] version` do `pyproject.toml`**, lida por `apps.core.version`. Não duplique.
- `towncrier` e `bump-my-version` estão no `.venv` (`requirements/development.txt`); config no
  `pyproject.toml` (`commit=false`, `tag=false`: quem commita e taggeia é esta skill).
- `bump-my-version` precisa de `--allow-dirty` depois do `towncrier build`.
- Nível: `minor` com `feature` ou `removal` no ciclo; `patch` com o resto; `major` só com o autor.
- A guarda `python -m apps.core.release_guard --tag vX.Y.Z` recusa tag fora do formato, fora de
  `origin/main`, com versão diferente no `pyproject.toml` ou sem seção no `CHANGELOG.md`, e imprime a tag
  anterior: o **alvo de rollback**.
- O workflow `.github/workflows/release.yml` (dispatch com `tag`) roda a mesma guarda e, com
  `vars.DEPLOY_ENABLED == 'true'`, pede ao Dokploy o deploy do compose e espera `/health/`.

## Procedimento

### 0. Pré-checagem
```bash
gh auth switch --user o-accioly 2>/dev/null; gh auth setup-git 2>/dev/null
git fetch origin main --tags --quiet
git status --porcelain                                   # worktree limpa
gh run list --workflow release.yml --limit 3             # nenhuma release em curso
git switch -c release/vX.Y.Z origin/main                 # renomeie depois do passo 1
ls changelog.d/*.md | grep -v README                     # há o que lançar?
```
Sem fragmento pendente, não há o que lançar: confirme com o autor. Release em curso: espere.

### 1. Versão nova
`grep -m1 '^version' pyproject.toml` e os tipos em `changelog.d/` decidem o nível.

### 2. Changelog
```bash
.venv/bin/towncrier build --version X.Y.Z --draft        # revise: voz do visitante, sem jargão
.venv/bin/towncrier build --version X.Y.Z --yes          # escreve o CHANGELOG.md e apaga os fragmentos
.venv/bin/python -m apps.core.changelog_lint
```

### 3. Versão
```bash
.venv/bin/bump-my-version bump <patch|minor|major> --allow-dirty
grep -m1 '^version' pyproject.toml                       # confere X.Y.Z
```

### 4. Commit e PR de release
```bash
git add CHANGELOG.md pyproject.toml changelog.d/
git commit -F- <<'MSG'
chore(release): vX.Y.Z

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
MSG
```
Siga a skill `pr` a partir do passo 5 (`/audit` é N0 aqui), com o changelog da versão no corpo. CI verde
⇒ o autor mergeia (ou pede o merge). CI vermelho ⇒ **nada é publicado**: corrija num PR normal e recomece.

### 5. Tag e guarda
```bash
git fetch origin main --tags --quiet
git show origin/main:pyproject.toml | grep -m1 '^version'      # o merge trouxe X.Y.Z?
git tag -a vX.Y.Z -m "vX.Y.Z" origin/main
.venv/bin/python -m apps.core.release_guard --tag vX.Y.Z       # guarde o previous= (rollback)
git push origin vX.Y.Z
```
Guarda vermelha ⇒ `git tag -d vX.Y.Z`, não publique, investigue.

### 6. Deploy e comprovação
```bash
gh workflow run release.yml -f tag=vX.Y.Z
gh run watch "$(gh run list --workflow release.yml --limit 1 --json databaseId --jq '.[0].databaseId')" --exit-status
```
- Job `deploy` pulado: `DEPLOY_ENABLED` não está ligado. Faça pelo Dokploy (skill `dokploy`, sempre o do
  oAccioly), sem imprimir resposta da API (ela traz o ambiente com segredos).
- Confira no ar: `/health/` responde, a versão servida é X.Y.Z, as páginas abrem nos três idiomas.
- Falhou depois do deploy: rode o workflow com a tag anterior (`previous=` da guarda) e reporte.

### 7. Reportar
Versão anterior → nova, nível, quantos fragmentos, PR e CI de release, tag publicada, alvo de rollback,
resultado do workflow e a checagem no ar.

## Gotchas

- `towncrier build` **apaga** os fragmentos: só depois de revisar o `--draft`.
- Não edite `CHANGELOG.md` à mão (o hook `protect_files.sh` bloqueia); nota publicada só muda com pedido
  editorial do autor.
- Nunca empurre direto na `main` nem force push: a release chega lá por PR.
