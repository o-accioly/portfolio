# Portfólio — instruções do projeto

Site pessoal de Gabriel Accioly e vitrine das práticas dele: Django 6 com Postgres, Redis e Channels
(ASGI), admin com Jazzmin, Tailwind v4 pela CLI standalone (`django-tailwind-cli`) e JavaScript em módulos ES
sem bundler. **Sem Node no projeto.** Repositório público: tudo aqui é amostra de trabalho. A organização
segue a do Diapasão, o SaaS do autor: `apps/<nome>/`, settings por ambiente, templates na raiz, notas de
versão com towncrier.

Aqui fica só o que vale em quase toda sessão. O produto está em `PRODUCT.md`, o sistema visual em `DESIGN.md`
e o processo de tela em `.claude/rules/frontend.md` (carrega ao tocar template, CSS ou JS).

## Regras que valem sempre

1. **Nada que exponha cliente.** O repositório é público. Print só de página pública ou de ambiente de
   demonstração; nenhum dado real de terceiros em imagem, texto, teste ou commit. Na dúvida, não entra.
2. **Fato com fonte.** Número, data, cargo e tecnologia vêm do LinkedIn do autor, do README do projeto ou do
   site no ar. Não invente depoimento, cliente, métrica ou tecnologia que o projeto não usa. Fato novo que
   não dá para conferir vira pergunta ao autor.
3. **Três idiomas, uma estrutura; o inglês é a fonte.** Texto de interface nasce em inglês em
   `apps/site/content/en.py` (e, por funcionalidade, em `content/features/<nome>.py`) e é espelhado em
   `pt_br` e `es`, chave por chave:
   `test_content.py` reprova estrutura diferente e placeholder perdido. Não há gettext: o texto é dado
   estruturado (listas, links, chaves de seção) e o teste de estrutura pega a tradução que falta, o que o
   `.po` não pega. Detecção de idioma e prefixos de URL continuam sendo do Django.
4. **Dados no banco, interface no código.** Projetos, tecnologias, trajetória e perfil são models com campos
   por idioma (django-modeltranslation), editados no admin. O estado versionado é o
   `seed/*.json` de cada app de conteúdo (`skills`, `profile`, `projects`), carregado por migração;
   editou no admin ou no backstage, rode `manage.py content_seed --export` e commite os JSON. Views não consultam models: leem de
   `selectors.py`, que cacheia no Redis e é invalidado por sinal.
5. **Número em CSS se monta no Python.** O template localiza float (`12,5` em pt-BR) e quebra o estilo em
   silêncio. Valor de `style=""` chega pronto como string (`Shot.pan_css`, `left`, `width`).
6. **Segredo fora do repositório.** Configuração por variável de ambiente (`.env.example`); `.env` não é
   versionado.

## Idioma do código

Código, identificadores, comentários e docstrings em inglês. **O inglês é o idioma-fonte e o padrão**:
texto visível, seeds, admin e backstage nascem em inglês; português e espanhol são traduções.
`README.md` e `docs/` em inglês (vitrine pública, lida por quem contrata fora do Brasil); este arquivo,
`PRODUCT.md`, `DESIGN.md` e `.claude/` em português.

## Rodar e testar

- Serviços locais: `docker compose -f docker-compose.dev.yml up -d` (Postgres em 5442, Redis em 6382).
  Depois `.venv/bin/python manage.py migrate`.
- Servidor com CSS em watch: `.venv/bin/python manage.py tailwind runserver` (Daphne: WebSocket incluso).
- Só compilar o CSS: `.venv/bin/python manage.py tailwind build` (os arquivos gerados `static/css/app.css` e `backstage.css` não
  são versionados).
- Testes: `DJANGO_SETTINGS_MODULE=config.settings.testing .venv/bin/python manage.py test apps`. Lint e
  formato: `.venv/bin/ruff check .` e `.venv/bin/ruff format .`; tipos: `.venv/bin/mypy apps config`;
  segurança: `.venv/bin/bandit -c pyproject.toml -r apps config`. Tudo de uma vez: `scripts/ci/local_ci.sh`.
- Prints: `scripts/capture.py` (ver `docs/content.md`). Capturas de revisão de tela: `scripts/review_shots.py`, que
  grava em `.impeccable/review/` (fora do git).

## Checklist por tarefa

1. Texto novo nos três idiomas, com o teste passando. Mudança visível ganha um fragmento em
   `changelog.d/` (ver o README de lá); `python scripts/ci/changelog_lint.py` confere.
2. Tela tocada: olhar o resultado renderizado em 1440 px e 390 px, tema claro e escuro, antes de dizer que
   terminou (`rules/frontend.md`).
3. `ruff` e testes verdes.
4. Commit e push só quando o autor pedir.

## Onde está o detalhe

- **Design:** skill `impeccable`, com `PRODUCT.md`, `DESIGN.md` e o contrato de direção em
  `.impeccable/surfaces/`.
- **Estrutura do código:** `docs/architecture.md`.
- **Release e operação:** `docs/operations.md` (towncrier, bump-my-version, tag, `release.yml`, rollback).
