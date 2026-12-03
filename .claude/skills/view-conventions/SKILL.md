---
name: view-conventions
description: 'Convenções de views, URLs e consumers do portfólio: CBV sempre, view fina lendo de selectors, páginas públicas só GET e cacheáveis, backstage com mixin base e permissão declarada (modulo.acao, nega por padrão), auditoria em toda escrita, ação destrutiva com permissão maior, IDOR responde 404, redirect só com url_has_allowed_host_and_scheme, WebSocket com limites. Use ao criar ou editar views.py, urls.py, consumers, middleware ou context processors.'
allowed-tools: Read, Grep, Glob
---

# Views, URLs e consumers (CONFIRA AO EDITAR)

## 1. CBV sempre, com a base certa

Código novo é class-based. A base carrega o gate da superfície:

| Superfície | Base | Garante |
|---|---|---|
| Site público (`i18n_patterns`) | `TemplateView`/`DetailView` lendo de `selectors.py` | só GET, nada de dado privado |
| Backstage (console de staff) | o mixin base do backstage (`apps/backstage/`) + permissão declarada | login, papel ativo, permissão por ação, auditoria |
| Admin do Django | `ModelAdmin` em `DJANGO_ADMIN_URL` (nunca `/admin/`, que é isca 404) | permissões do Django |
| Endpoints de consentimento, analytics, PWA | view mínima, POST com CSRF | entrada validada e limitada |

## 2. Backstage: permissão por ação, nega por padrão

- **Toda view do backstage herda o mixin base** e declara `permission_required = "modulo.acao"` (ou o
  mapa por método). View sem permissão declarada responde **403**: o mixin nega por padrão, e um teste de
  catraca percorre as rotas `backstage:` procurando a que não declara.
- GET exige `modulo.view`; escrita exige `add`/`change`; **ação destrutiva** (apagar, despublicar, trocar
  papel, expurgar dados de visitante, girar segredo) exige permissão **maior** (`modulo.delete` ou a ação
  especial) e confirmação por POST.
- View com vários `action=` no POST confere a permissão de **cada** ramo, inclusive o padrão.
- **Toda escrita gera um registro de auditoria**: quem, quando, ação, objeto e o diff dos campos — sem
  senha, token ou dado pessoal no diff. O registro é gravado na mesma transação da escrita.
- Botão ou link para ação sem permissão **não aparece** no template; a view confere de novo.
- Usuário que não é staff não vê nem a existência do backstage (302 para o login, depois 403).

## 3. IDOR responde 404

`get_queryset()` filtra pelo que o usuário pode ver **antes** do `get_object()`. Objeto fora do alcance ou
inexistente responde **404**, nunca 403: 403 confirma que o recurso existe. FK que chega no POST é conferida
contra o mesmo escopo.

## 4. View fina

Regra, agregação e integração vão para `selectors.py` (leitura, com cache) e `services.py` (escrita). A view
resolve permissão, monta o contexto e responde. Página pública não consulta model direto: página quente
custa zero consulta.

## 5. Entrada e saída

- **Redirect com input** (`next`, `back`, Referer) só depois de
  `url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}, require_https=request.is_secure())`.
  `startswith("/")` não basta (`//evil.com` passa). A regra semgrep `.semgrep/open-redirect.yml` cobra.
- GET nunca escreve. POST sempre com CSRF; `csrf_exempt` não entra (o `check_diff` barra).
- Corpo de requisição com tamanho máximo e schema conferido (JSON de analytics, consentimento).
- `JsonResponse` para dado; HTML só por template com autoescape. `mark_safe` só sobre conteúdo
  sanitizado (`nh3`) e com o motivo no comentário.

## 6. WebSocket (presença)

Consumer valida a origem (`AllowedHostsOriginValidator`), limita conexões por IP, mensagens por segundo
(token bucket) e tamanho da mensagem, descarta campo desconhecido, não guarda nada e não repassa texto livre
a outros clientes: só números validados (posição) e identificadores do servidor.

## 7. Middleware e context processor

Rodam em toda requisição: nada de consulta sem cache, nada de I/O externo. Context processor devolve
valores prontos ou preguiçosos.

## 8. URLs

Nome em toda rota; `reverse`/`{% url %}` sempre, nunca caminho escrito à mão. URL absoluta do próprio site
vem de `SITE_URL`, nunca de string no código.
