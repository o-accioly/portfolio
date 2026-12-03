---
name: testing-guide
description: 'Padrões de teste do portfólio: runner do Django no Postgres, TEST_DB_NAME para rodadas paralelas, matriz de acesso por persona no backstage (anônimo 302 para o login, sem papel 403, papel sem a permissão 403, IDOR 404, destrutiva exige permissão maior, escrita auditada), contagem de consultas (página quente zero), invalidação de cache, três idiomas, consumers de WebSocket. Use ao criar ou editar testes ou ao fechar uma feature.'
allowed-tools: Read, Grep, Glob, Bash
---

# Testes (CONFIRA AO FECHAR UMA FEATURE)

Testes moram em `apps/<app>/tests/test_*.py` e usam o runner do Django (`unittest`), no **Postgres**, como
em produção.

```bash
docker compose -f docker-compose.dev.yml up -d
DJANGO_SETTINGS_MODULE=config.settings.testing .venv/bin/python manage.py test apps.<app>   # o laço local
DJANGO_SETTINGS_MODULE=config.settings.testing .venv/bin/python manage.py test apps --parallel auto
```
Duas worktrees ao mesmo tempo colidem no banco de teste: `TEST_DB_NAME=test_portfolio_<algo>` isola (o
`scripts/ci/local_ci.sh --only tests` já põe o nome da worktree). O CI roda a suíte inteira.

## 1. Base certa

- `SimpleTestCase` quando não há banco (conteúdo, protocolo, funções puras): é mais rápido.
- `TestCase` com `setUpTestData` para dado compartilhado; o seed das migrações já está no banco.
- Cache e canais nos testes são em memória (`config/settings/testing.py`); limpe o cache no `setUp` do teste
  que depende dele.

## 2. Matriz de acesso do backstage (OBRIGATÓRIO em tela nova)

Toda rota do backstage declara o resultado esperado por persona, num teste só:

| Persona | GET | POST que escreve |
|---|---|---|
| anônimo | **302 para o login** (com `next`) | 302 para o login, nada gravado |
| usuário sem papel / sem staff | **403** | 403, nada gravado |
| papel **sem** a permissão da ação | **403** | 403, nada gravado |
| papel com `modulo.view` | 200 | 403 se a ação pede `add`/`change`/`delete` |
| papel com a permissão da ação | 200 | 302/200 **e um registro de auditoria** |
| objeto fora do alcance ou inexistente (IDOR) | **404** | **404** |

Detalhes que separam teste bom de decorativo:
- **Ação destrutiva** é 403 para quem tem só `change`: teste o "não", não só o "sim".
- **IDOR é 404, nunca 403** (403 confirma que o objeto existe). Troque o pk na URL e a FK no POST.
- **Escrita auditada:** confira o registro (ator, ação, objeto) e que o diff não traz segredo.
- **Catraca de rotas:** um teste percorre as URLs `backstage:` e reprova view sem permissão declarada.
- Botão sem permissão **não aparece** no HTML da persona sem ela (`assertNotContains` pelo `href`).

Personas e um helper `assert_access(url, method, {persona: esperado})` moram nos testes do backstage; se
ainda não existem, nascem com a primeira tela. Não monte usuário à mão em cada arquivo.

## 3. Consultas e cache (o que a vitrine promete)

```python
with self.assertNumQueries(0):          # página quente: tudo do cache
    self.client.get(url)
```
- Página pública: contagem **fixa** a frio (não cresce com o número de projetos) e **zero** a quente.
- Invalidação: edite pelo model (como o admin faz) e confira a mudança na **requisição seguinte**.
- Lista nova: teste com 1 e com N itens e a mesma contagem.

## 4. O que testar por camada

| Camada | Testar | Não testar |
|---|---|---|
| Selector / service | regra, projeção, cache, idioma | — |
| View | status por persona, `response.context[...]`, redirect, cabeçalhos (CSP, cache) | HTML literal de layout |
| Model | restrição (`assertRaises(IntegrityError)`), `save()` próprio | campo que só declara tipo |
| Conteúdo | os três idiomas com a mesma estrutura e os mesmos placeholders | o texto em si |
| Template | `<!--` e `{#` não vazam; botão sem permissão some | estilo |
| Consumer | `WebsocketCommunicator`: origem recusada, limite de taxa e tamanho, nada persistido | — |
| Consentimento e analytics | sem consentimento nada identifica; retirar apaga; retenção expira | — |

## 5. Idioma e SEO

Toda página nova responde nos três prefixos (`/pt-br/`, `/en/`, `/es/`) com `hreflang`, canonical e
JSON-LD coerentes; o teste de SEO existente é o modelo.

## 6. Mock só na fronteira

HTTP externo, Sentry, Dokploy. Nunca o próprio código sob teste. `assertRaises(IntegrityError)`, nunca
`Exception`.

## 7. Guardas do repositório

`python -m unittest discover scripts/ci/tests` testa o `check_diff.py`; regra nova nele nasce com caso
positivo e negativo, montando o valor sensível em tempo de execução (nunca literal no arquivo).
