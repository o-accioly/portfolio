---
name: model-conventions
description: 'Convenções de models e migrations do portfólio: bases abstratas de apps/core, restrições e índices nomeados no banco, campos por idioma (modeltranslation) nos três idiomas, seed versionado em JSON, cache por versão invalidado por sinal, dado de visitante mínimo (hash, retenção, apagar com o consentimento), permissões do backstage e migração expand-contract. Use ao criar ou editar models.py, migrations, seed ou signals.'
allowed-tools: Read, Grep, Glob
---

# Models e migrations (CONFIRA AO EDITAR model, migração, seed ou sinal)

Os apps moram em `apps/<nome>/`; os nomes mudam com a organização do projeto, as regras não.

## 1. Bases e integridade

- Herde as bases de `apps/core/models.py` em vez de reinventar: `TimeStampedModel` (`created_at`,
  `updated_at`, que alimentam `lastmod` do sitemap e a invalidação), `OrderedModel` (`position` editável no
  admin), `SingletonModel` (tabela de uma linha, `get_solo()`).
- **Restrição no banco** (`UniqueConstraint`, `CheckConstraint`) em vez de validação só no form: o banco é a
  camada que ninguém contorna. Toda restrição e todo índice com `name=` explícito e estável.
- Índice composto no filtro e na ordem que a lista usa (`is_published, position`); FK usada em filtro de
  lista que cresce tem índice.
- Identificador, `verbose_name`, `help_text` e rótulos de escolha em inglês (o idioma-fonte do projeto).
- `on_delete` pensado: `PROTECT` para o que não pode sumir em cascata (papel em uso, documento legal
  aceito), `CASCADE` só para o que é parte do pai.

## 2. Texto em três idiomas

Campo que o visitante lê é registrado no `translation.py` do app (django-modeltranslation) e preenchido em
**en (fonte, obrigatório), pt-BR e es**. O seed carrega os três; o teste de integridade do seed reprova idioma vazio. Texto de
interface (rótulo, botão) não é model: fica em `content/`.

## 3. Seed versionado

O estado publicado vive em `apps/<app>/seed/*.json`, carregado por migração de dados. Editou no admin?
`manage.py content_seed --export` e commite o JSON (o teste confere que a exportação é idêntica ao
arquivo). O seed é **público**: nenhum dado de cliente, e-mail, telefone ou documento de terceiro — o
`scripts/ci/check_diff.py` barra, mas a decisão é sua antes dele.

## 4. Cache e sinal

Views não consultam models: leem de `selectors.py`, que cacheia cada projeção por idioma com
`apps.core.cache.cached`, sob a versão única do conteúdo do site. O `ready()` do app chama
`invalidate_on_change(*self.get_models(), m2m=...)`, que incrementa a versão em `post_save`, `post_delete` e
`m2m_changed` (com `dispatch_uid`). **Model novo que alimenta uma projeção entra nesse laço**, inclusive
tabela intermediária de M2M — senão a edição no admin não aparece até o cache expirar. Outros receptores
ficam no `signals.py` do app, ligados por `signals.connect()` no `ready()` (nunca na importação do
`models.py`); um app de domínio que precisa de auditoria chama `apps.core.audit.request_audit`, nunca o
backstage direto. Teste: editar e ver a
mudança na requisição seguinte; página quente com `assertNumQueries(0)`.

## 5. Dado de quem visita (LGPD)

Model que guarda algo de visitante (consentimento, analytics, presença):
- guarda o **mínimo**: IP só como hash com sal, nunca cru; user agent reduzido a família;
- tem **retenção** declarada (`ANALYTICS_RETENTION_DAYS` e afins) e um comando ou tarefa que apaga o vencido;
- é apagado quando o consentimento é retirado;
- não aparece em log, Sentry nem no seed.

## 6. Backstage

Model administrado no console de staff declara suas permissões no formato `modulo.acao` (`view`, `add`,
`change`, `delete` e as ações especiais), e toda escrita nele passa pelo registro de auditoria (skill
`view-conventions`). Nada de `is_staff` como permissão.

## 7. Migração expand-contract

No deploy o contêiner `migrate` aplica o schema antes do `web` novo subir, e o `web` antigo pode servir
nesse intervalo: **toda migração roda com o código antigo e com o novo**. Drop ou rename de coluna, `NOT
NULL` sem default e troca de tipo vão em **dois** deploys: primeiro o aditivo (coluna nova nula, backfill,
código que aceita os dois), depois a remoção. Migração de dados com `RunPython` tem `reverse_code` (ou
`noop` justificado) e não importa o model direto (use `apps.get_model`).

## 8. Depois de mexer

```bash
DJANGO_SETTINGS_MODULE=config.settings.testing .venv/bin/python manage.py makemigrations <app>
DJANGO_SETTINGS_MODULE=config.settings.testing .venv/bin/python manage.py makemigrations --check --dry-run
```
O hook `check_migrations.sh` avisa no fim do turno se sobrou migração pendente.
