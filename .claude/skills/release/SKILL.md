---
name: release
description: 'Corta versão do portfólio: junta os fragmentos no CHANGELOG.md, sobe a versão no pyproject.toml, leva o commit de release à main por PR com CI verde, cria e empurra a tag vX.Y.Z; o workflow Release promove as imagens que o CI já publicou para esse commit, faz o deploy no Dokploy por digest, espera /health/ reportar o commit e volta sozinho se falhar. Todo deploy passa por aqui. Use para "lançar versão", "subir pra produção" ou `/release`.'
allowed-tools: Bash, Read, Grep, Glob
---

# /release — versão nova, tag e deploy

Objetivo: transformar os fragmentos acumulados em `changelog.d/` numa versão publicada pela tag `vX.Y.Z`
em `main`. **Não existe deploy sem release.** Chamar `/release` é o pedido do autor para commitar, empurrar
e taggear a versão preparada; empurrar a tag **é** o deploy (o workflow faz o resto). Mergear o PR de
release continua sendo do autor, a menos que ele peça.

## Fatos (não reinventar)

- **Versão = `[project] version` do `pyproject.toml`**, lida por `apps.core.version`. Não duplique.
- `towncrier` e `bump-my-version` estão no `.venv` (`requirements/development.txt`); config no
  `pyproject.toml` (`commit=false`, `tag=false`: quem commita e taggeia é esta skill).
- `bump-my-version` precisa de `--allow-dirty` depois do `towncrier build`.
- Nível: `minor` com `feature` ou `removal` no ciclo; `patch` com o resto; `major` só com o autor.
- A guarda `python scripts/ci/release_guard.py --tag vX.Y.Z` recusa tag fora do formato, fora de
  `origin/main`, com versão diferente no `pyproject.toml` ou sem seção no `CHANGELOG.md`, e imprime a tag
  anterior: o **alvo de rollback**.
- **Constrói uma vez, promove o digest.** O `ci.yml` publica, a cada push na `main`, as imagens
  `ghcr.io/o-accioly/portfolio` e `ghcr.io/o-accioly/portfolio-worker` com a tag `sha-<commit>`, proveniência
  e SBOM atestados. O release nunca recompila.
- O workflow `.github/workflows/release.yml` dispara **sozinho no push da tag** `v*.*.*`: guarda → `promote`
  (espera `sha-<commit da tag>`, `gh attestation verify`, Trivy, tag `vX.Y.Z` no mesmo digest) → `deploy`
  (ambiente `production`: troca `WEB_DIGEST`/`WORKER_DIGEST` no Dokploy via `scripts/deploy/dokploy.py`,
  deploy, espera a implantação e o `/health/` com o commit da tag; falhou ⇒ devolve os digests anteriores e
  reimplanta) → `mark` (tags `production` e `production-previous`).
- A tag tem de ser empurrada **com a credencial do autor** (`gh auth switch --user o-accioly`): tag criada
  pelo `GITHUB_TOKEN` não dispara workflow, e a regra de tags só deixa o autor criá-las.
- `docker-compose.yml` mudou desde a release anterior? O compose do Dokploy é *Raw*: o autor cola o novo
  antes do push da tag (o deploy avisa no log quando difere).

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
.venv/bin/python scripts/ci/changelog_lint.py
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
.venv/bin/python scripts/ci/release_guard.py --tag vX.Y.Z       # guarde o previous= (rollback)
git diff --quiet <previous> vX.Y.Z -- docker-compose.yml || echo "compose mudou: autor cola no Dokploy"
gh run list --workflow ci.yml --branch main --limit 1          # CI da main verde para esse commit?
git push origin vX.Y.Z                                         # dispara o workflow Release
```
Guarda vermelha ⇒ `git tag -d vX.Y.Z`, não publique, investigue. Compose mudou ⇒ espere o autor confirmar
que colou o novo no Dokploy antes do push.

### 6. Acompanhar e comprovar
```bash
gh run watch "$(gh run list --workflow release.yml --event push --limit 1 --json databaseId --jq '.[0].databaseId')" --exit-status
curl -fsS -A portfolio-release https://oacciolyfaz.com/health/      # version X.Y.Z, commit da tag
```
- `promote` esperando `sha-<commit>`: o CI da `main` ainda roda ou falhou para esse commit (espera até 25 min).
- `deploy` vermelho: o workflow já tentou o rollback; leia o passo "Roll back" e confira o `/health/`.
  Sem alvo de rollback (primeira release do fluxo): siga "Manual rollback" em `docs/operations.md`.
- Redeploy ou volta para uma release anterior: `gh workflow run release.yml --ref vA.B.C -f tag=vA.B.C`.
- Nunca chame a API do Dokploy na mão sem o autor pedir (skill `dokploy`, sempre o do oAccioly), e nunca
  imprima a resposta: ela traz o ambiente com os segredos.
- Confira no ar: as páginas abrem nos três idiomas.

### 7. Reportar
Versão anterior → nova, nível, quantos fragmentos, PR e CI de release, tag publicada, alvo de rollback,
resultado do workflow e a checagem no ar.

## Gotchas

- `towncrier build` **apaga** os fragmentos: só depois de revisar o `--draft`.
- Não edite `CHANGELOG.md` à mão (o hook `protect_files.sh` bloqueia); nota publicada só muda com pedido
  editorial do autor.
- Nunca empurre direto na `main` nem force push: a release chega lá por PR.
