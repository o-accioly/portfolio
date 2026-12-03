# Portfólio de Gabriel Accioly

Site pessoal em **Django 6, Postgres, Redis, Channels e Tailwind CSS v4**, sem Node no projeto. Mostra os
produtos em que trabalho num monitor 3D que assume cinco formatos de tela, e as tecnologias de cada um numa
matriz de roteamento. É também a vitrine de como organizo um projeto Django: dados em models com admin,
cache com invalidação, segurança de cabeçalho a cabeçalho, consentimento registrado, CI e release com notas
de versão.

*Personal portfolio built with Django, Postgres, Redis, Channels and Tailwind CSS: a studio mixing console
where each product is a track and a single 3D device morphs between ultrawide, desktop, laptop, tablet and
phone.*

## O que tem aqui

- **Monitor 3D em CSS puro.** Um único corpo vira monitor ultrawide, monitor, notebook, tablet e celular
  interpolando largura, altura e raio (`theme/app.css`, bloco `.dv`). A tela é um `<img>` real, nítido e
  com texto alternativo. O print rola até o fim e o monitor "navega" para a próxima página do mesmo site.
- **Faixas com medidores.** Cada produto é um canal da mesa: escadas de LED mostram quantas tecnologias
  dele estão em cada grupo, e o fader abre o projeto.
- **Páginas separadas.** Início (monitor, faixas, o que eu faço, processo), Projetos (cada produto com
  problema, destaques, tecnologias e mockups de notebook e celular), uma página por projeto (com todas as
  telas capturadas), Sobre (história, trajetória, empresa e perguntas frequentes) e Tecnologias (o porquê de
  cada grupo e a matriz de habilidades).
- **Matriz de habilidades.** Na página de Tecnologias, cada linha é uma tecnologia e cada coluna um produto.
  Isolar um produto apaga o que está fora da mixagem dele.
- **SEO e leitura por IA.** Título, descrição, canonical, `hreflang` (com `x-default`), Open Graph com
  imagem por página e JSON-LD em todas as páginas (`Person`, `Organization`, `WebSite`, `ProfilePage`,
  `FAQPage`, `BreadcrumbList`, `CreativeWork` por projeto), todos ligados pelo mesmo `@id`, para que
  "Gabriel Accioly", "oAccioly" e "oAccioly Faz" apontem para a mesma pessoa e a mesma empresa. O
  `robots.txt` libera buscadores e assistentes de IA, o `sitemap.xml` lista as páginas nos três idiomas e
  `/llms.txt` e `/llms-full.txt` resumem o site em texto puro para modelos de linguagem.
- **Idioma automático.** `/` redireciona para `/pt-br/`, `/en/` ou `/es/` conforme o `Accept-Language` do
  navegador (`LocaleMiddleware` + `i18n_patterns`). Quem não pede nenhum dos três recebe inglês.
- **Tema automático.** Claro ou escuro pelo sistema, com `light-dark()` nos tokens; o interruptor "Luz do
  estúdio" permite fixar a escolha.
- **Sem JavaScript, continua funcionando.** O conteúdo todo vem do servidor; os scripts são módulos ES sem
  bundler e só acrescentam interação. Com `prefers-reduced-motion`, cada cena já nasce no estado final.

## Rodar

Postgres e Redis sobem em contêiner, em portas de loopback que não brigam com outros projetos (5442 e 6382):

```bash
docker compose -f docker-compose.dev.yml up -d
```

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements/development.txt
```

```bash
cp .env.example .env
```

```bash
.venv/bin/python manage.py migrate
```

```bash
.venv/bin/python manage.py tailwind runserver
```

A migração `portfolio.0002_seed` carrega projetos, tecnologias, trajetória e perfil de
`seed/*.json` de `apps/skills`, `apps/profile` e `apps/projects` (migrações `0002_seed`), então o banco novo já mostra o site inteiro. O último comando baixa a
CLI do Tailwind na primeira vez, recompila o CSS a cada mudança e sobe o servidor (Daphne, com WebSocket) em
`http://localhost:8000`. O admin fica em `/painel/` (o caminho vem de `DJANGO_ADMIN_URL`; `/admin/` é só uma
isca que responde 404):

```bash
.venv/bin/python manage.py createsuperuser
```

Editou projetos no admin? Grave de volta no arquivo versionado e commite o JSON:

```bash
.venv/bin/python manage.py content_seed --export
```

## Testar

```bash
DJANGO_SETTINGS_MODULE=config.settings.testing .venv/bin/python manage.py test apps
```

Os testes rodam no Postgres, como em produção. Cobrem idioma, páginas nos três idiomas, metadados de busca,
integridade do seed (os três idiomas preenchidos, exportação idêntica ao arquivo), restrições do banco,
cache (página quente sem consulta nenhuma, edição no admin aparecendo na requisição seguinte),
consentimento, analytics, cursores ao vivo e o PWA. O CI roda também `ruff`, `bandit`, `pip-audit`,
`makemigrations --check`, `check --deploy` e o build da imagem com Trivy.

## Estrutura

| Caminho | Conteúdo |
|---|---|
| `config/settings/` | `base.py` (tudo, por variável de ambiente), `development.py`, `production.py`, `testing.py` |
| `config/asgi.py` | HTTP para o Django, WebSocket para o Channels (cursores ao vivo) |
| `apps/core/` | Models abstratos, contexto global, saúde, CSP do admin, versão, catraca de notas e guarda de release |
| `apps/home/` | Páginas públicas (início, autor, tecnologias, 404), moldura comum, SEO, sitemap e `llms.txt` |
| `apps/home/content/` | Texto de interface em inglês (fonte), português e espanhol, com a mesma estrutura |
| `apps/projects/` | Projetos, destaques, ficha, camadas e telas; o monitor e o seed `projects.json` |
| `apps/skills/` | Tecnologias e grupos (os barramentos da mesa); seed `skills.json` |
| `apps/profile/` | Autor, empresa e trajetória; seed `profile.json` |
| `apps/backstage/` | Console da equipe: papéis, permissões por módulo e ação, auditoria e troca de mídia |
| `apps/legal/` | Termos de uso, política de privacidade e de cookies, versionados e editáveis no admin |
| `apps/consent/` | Banner e registro de consentimento (prova, versão da política, IP só como hash) |
| `apps/analytics/` | Analytics próprio: contagem agregada sem cookie e, com consentimento, visitas |
| `apps/presence/` | Cursores ao vivo e contador de pessoas, por WebSocket, sem guardar nada |
| `apps/pwa/` | Manifesto, service worker, página offline e ícones |
| `templates/` | Um diretório por app, separado do código Python |
| `theme/` | `app.css` (tokens e peças da mesa) e `components/` (uma folha por funcionalidade) |
| `static/js/` | Módulos ES: monitor, matriz, luz, revelações, tom de 440 Hz, consentimento, cursores |
| `static/shots/` | Prints e gravações dos produtos e `manifest.json` |
| `changelog.d/` | Fragmentos das notas de versão (towncrier) |
| `.github/workflows/` | CI, release e auditoria noturna de dependências |
| `scripts/` | Captura de telas, imagens de compartilhamento e ícones |

## Prints

Só páginas públicas são capturadas:

```bash
.venv/bin/pip install pillow playwright
```

```bash
.venv/bin/python scripts/capture.py
```

O script usa o Chromium do Playwright ou, se ele não estiver instalado, o Chrome do sistema. Para acrescentar
um site ou uma página interna, edite `SITES` no script (a primeira página, `home`, é a capa; as outras são
para onde o monitor navega). O que já existe em disco não é refeito sem `--force`.

**Telas internas** (atrás de login) entram à mão, sempre de um ambiente com dados de demonstração: nenhum
dado de cliente entra neste repositório. Há dois jeitos:

- **Na galeria "Por dentro"** da página do projeto: salve `static/shots/<projeto>/inside-<dispositivo>-<nome>.webp`.
  Se houver um `.webm` ou `.mp4` com o mesmo nome, a gravação toca no lugar da imagem (é assim que o Diapasão
  mostra o painel da loja demo Casa do Som). A legenda é uma tela do projeto no admin, na seção "Galeria por
  dentro", com a chave igual ao `<nome>` do arquivo.
- **No monitor 3D**, como páginas do produto: salve `<dispositivo>-home.webp` (primeira tela) e
  `<dispositivo>-<página>-full.webp`, como as capturas públicas, e marque "telas de demonstração" no projeto,
  no admin (é assim que o ZipZap mostra o painel). Tamanhos de tela sem captura ficam
  desativados no seletor.

Depois, regenere o manifesto.

```bash
.venv/bin/python scripts/capture.py --manifest
```

## Imagens de compartilhamento

Os cartões de Open Graph saem dos mesmos templates, tokens e prints do site. Com o servidor de
desenvolvimento no ar (as rotas `/og/<chave>/` só existem com `DEBUG`), rode:

```bash
.venv/bin/python scripts/og_images.py
```

Refaça depois de trocar a capa de um projeto, o texto da primeira tela ou a lista de projetos.

## Engenharia

- **Dados.** Postgres com o pool nativo do Django (psycopg 3). Models com restrições no banco
  (`UniqueConstraint`, `CheckConstraint`), índices nomeados e querysets com `prefetch_related`: a lista de
  projetos custa seis consultas, com 11 ou com 100 projetos.
- **Cache.** Redis com um banco lógico por assunto (páginas, sessões, canais). As projeções do portfólio são
  cacheadas por idioma sob um número de versão que um sinal incrementa a cada edição: página quente não
  toca no banco, e a edição no admin aparece na requisição seguinte.
- **Segurança.** CSP nativa do Django 6 com nonce, `Permissions-Policy` negando todas as APIs sensíveis,
  COOP, HSTS, cookies `Secure`/`HttpOnly`/`SameSite`, admin em caminho secreto com isca em `/admin/`, hash
  de senha scrypt, imagem sem root e `check --deploy` no boot e no CI.
- **Desempenho.** WhiteNoise com arquivos com hash, cache de um ano e cópias `.br`/`.gz` geradas no build;
  GZip para HTML; Gunicorn com workers Uvicorn (ASGI), reciclados periodicamente.
- **Compliance.** Termos, privacidade e cookies versionados; consentimento com prova registrada e renovação
  quando a política muda; analytics que só identifica a visita com consentimento e apaga tudo quando ele é
  retirado.

## Backstage

O console da equipe fica em `/backstage/` (em inglês, como o resto do projeto). O acesso é por papel
(`module.action`, com hierarquia), toda escrita vai para a auditoria e o 2FA é obrigatório.

Os segredos do 2FA ficam cifrados (AES-GCM) com as chaves de `BACKSTAGE_TOTP_KEYS`, separadas do
`DJANGO_SECRET_KEY`: trocar uma nunca derruba a outra. Para girar a chave do 2FA:

1. Gere uma chave nova: `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
2. Coloque-a **primeiro** em `BACKSTAGE_TOTP_KEYS` (a antiga continua depois dela) e faça o deploy.
3. Recifre tudo com a chave nova: `manage.py backstage_rewrap_totp`.
4. Tire a chave antiga da lista e faça o deploy.

Vídeo enviado na página de telas não é convertido na requisição: o original fica numa fila
(`TranscodeJob`, fora do caminho público de mídia) e `manage.py media_worker` gera as cópias leves
(WebM e MP4 para computador e celular, mais o pôster), publica tudo numa transação e registra a
auditoria em nome de quem enviou. A página mostra "aguardando", "convertendo" ou o erro; uma falha
tenta de novo duas vezes, com espera crescente. Em produção o worker é o serviço `media_worker` do
`docker-compose.yml` (alvo `worker` do `Dockerfile`, o único com ffmpeg). No desenvolvimento, com
`ffmpeg` instalado: `.venv/bin/python manage.py media_worker` (ou `--once` para um vídeo só). Os
vídeos versionados em `static/shots/` passam por `scripts/compress_media.py`.

Para girar o `DJANGO_SECRET_KEY` (vazamento, saída de alguém com acesso ao servidor), mova o valor atual
para `DJANGO_SECRET_KEY_FALLBACKS`, defina o novo e faça o deploy; sessões e assinaturas antigas continuam
válidas até você esvaziar a lista.

## Release

As notas de versão saem de fragmentos de uma linha em `changelog.d/` (regras no README de lá). Para lançar
a versão `X.Y.Z`:

```bash
.venv/bin/towncrier build --version X.Y.Z
```

```bash
.venv/bin/bump-my-version bump minor
```

Commite, faça o merge na `main`, crie a tag anotada `vX.Y.Z` e rode o workflow **Release** com ela. A guarda
(`python -m apps.core.release_guard`) confere que a tag está na `main`, que o `pyproject.toml` declara a
mesma versão e que o `CHANGELOG.md` tem a seção; só então o Dokploy recompila o compose e o workflow espera
`/health/` responder.

## Publicar

A imagem Docker é multi-estágio: compila o CSS e coleta os estáticos num estágio descartável e roda como
usuário sem privilégio. O `docker-compose.yml` de produção sobe Postgres, Redis, um contêiner que só aplica
as migrações e o `web`, que espera a migração terminar:

```bash
docker compose up -d --build
```

Em produção, defina no Dokploy `DJANGO_SECRET_KEY`, `DJANGO_ADMIN_URL`, `POSTGRES_PASSWORD`,
`DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` e `SITE_URL` (ver `.env.example`). `CONTACT_EMAIL`,
`REPO_URL` e `SENTRY_DSN` são opcionais.

O site no ar, em [oacciolyfaz.com](https://oacciolyfaz.com), roda no Dokploy como Docker Compose
(`docker-compose.yml`), puxando este repositório. As variáveis ficam na aba Environment do Dokploy; os
domínios `oacciolyfaz.com` e `www.oacciolyfaz.com` ficam na aba Domains (apontando para o serviço `web`,
porta 8000), e o `www` usa o middleware `portfolio-www-to-root@docker`, declarado no compose, para
redirecionar à raiz.

## Desenvolvimento com agentes

O projeto é mantido com Claude Code. [CLAUDE.md](CLAUDE.md) traz o que vale em toda sessão,
[PRODUCT.md](PRODUCT.md) descreve o produto e [DESIGN.md](DESIGN.md) o sistema visual; as regras de tela ficam
em `.claude/rules/`.

## Quem assina

O site é de Gabriel Accioly e fica no domínio da empresa dele, a **oAccioly Faz** (OACCIOLY FAZ LTDA, CNPJ
65.469.093/0001-43).

## Fontes

Anybody, Hanken Grotesk e Mynerve, servidas do próprio projeto, sob a SIL Open Font License.
