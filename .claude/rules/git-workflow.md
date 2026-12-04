# Regra — Git e worktree

**Tronco único: `main`.** Toda tarefa vive numa branch própria e chega à `main` por PR (`/pr`); a release
é uma tag `vX.Y.Z` em `main` (`/release`). Ninguém empurra direto na `main`, nem com força. Entrega e CI:
`rules/entrega-pr-release.md`.

**Commit e push só quando o autor pedir.** Chamar `/pr` ou `/release` é o pedido; terminar uma tarefa não é.
Merge de PR também é do autor, a não ser que ele peça.

## Worktree

Cada sessão trabalha numa worktree em `.claude/worktrees/<nome>`, na branch `claude/<nome>`. Antes de
editar:

```bash
git status --short          # o que já estava aqui é de outra sessão: preserve
git fetch origin main
```

- Rode git **de dentro da worktree** (ou `git -C <worktree>`). `cd <checkout-principal> && git …` commita
  na árvore errada.
- Várias sessões podem dividir a mesma worktree: `git add` só dos arquivos da tarefa, nunca `-A` às cegas;
  nada de `checkout --`, `reset --hard` ou `clean` sobre trabalho que não é seu.
- A pilha de `stash` é compartilhada entre worktrees: se precisar, `git stash push -u -m "<tag única>"` e
  `git stash apply <sha>`, nunca `pop` sem conferir. Prefira um commit WIP local.
- O `.venv` pode estar na worktree ou no checkout principal; `scripts/ci/local_ci.sh` acha os dois. O
  `.env` é local e nunca entra no git.

## Conta do GitHub

O repositório é `o-accioly/portfolio`; com outra conta ativa, o erro aparece como `Repository not found`:

```bash
gh auth switch --user o-accioly && gh auth setup-git
```

## Mensagem de commit

Conventional commits em **pt-BR**, no estilo do histórico (`git log --oneline`):

```
feat: hero mais forte, páginas separadas e SEO para busca e IA
fix(deploy): www.oacciolyfaz.com redireciona para a raiz
docs: como o site roda no Dokploy
chore(release): v1.1.0
```

Tipo (`feat`, `fix`, `perf`, `refactor`, `test`, `docs`, `chore`, `ci`, `build`), escopo opcional, assunto
no presente sem ponto final; corpo com o porquê quando não é óbvio. Toda mensagem termina com a linha:

```
Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
```

## O que nunca entra

`.env` e variações (só `.env.example`), dump, banco SQLite, chave, `.venv`, `staticfiles/`, `media/`,
`static/css/app.css` e `backstage.css` (gerados), `.impeccable/review/`, `.claude/settings.local.json`. O
`scripts/ci/check_diff.py` barra antes do commit; o `.gitignore` é a primeira linha, não a única.

## Histórico

Não reescreva o que já foi empurrado (rebase interativo, `commit --amend` em commit publicado, force push).
Conflito trivial (`changelog.d/`, imports, ordem de migração) se resolve; conflito de lógica vira pergunta.
