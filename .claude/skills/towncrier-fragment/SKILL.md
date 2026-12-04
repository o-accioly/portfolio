---
name: towncrier-fragment
description: 'Como escrever a nota de versão do portfólio: changelog.d/<slug-com-hifens>.<tipo>.md (feature, improvement, bugfix, security, removal, misc), uma linha em pt-BR para quem visita o site, pelo que a pessoa ganha, sem jargão, código ou nome de arquivo. Use ao criar arquivo em changelog.d/ ou ao fechar uma tarefa.'
allowed-tools: Read, Write, Glob, Bash
---

# Fragmento towncrier

**Mudança visível deixa um fragmento.** A catraca `python scripts/ci/changelog_lint.py --base origin/main`
(etapa `changelog` do CI e do `scripts/ci/local_ci.sh`) reprova a branch que muda `apps/`, `templates/`,
`static/`, `theme/` ou `config/` sem fragmento, e o fragmento fora da regra.

## Para quem é a nota

O `CHANGELOG.md` é público, como o repositório: quem lê é quem avalia o trabalho do autor (recrutador,
cliente, outro dev). Cada versão mostra **valor** (o que o site ganhou), **cuidado** (segurança,
privacidade, acessibilidade, velocidade) e **constância**. Nota mal escrita não é neutra: "corrige
comentário vazando" ensina que o site é frágil; esconder em `misc` o que dá trabalho de explicar apaga a
evolução.

## O tipo

**Muda algo para quem visita ou para os dados dele: o que vê, o que lê, a velocidade, a privacidade, a
segurança, o site no ar?**

| Tipo | Seção no CHANGELOG | Quando |
|---|---|---|
| `feature` | Novidades | página, seção, interação ou conteúdo novo |
| `improvement` | Melhorias | o que já existia ficou melhor (rapidez, leitura, acessibilidade, tema) |
| `bugfix` | Correções | algo que falhava volta a funcionar |
| `security` | Segurança e privacidade | proteção, consentimento, cabeçalho, dado pessoal |
| `removal` | Remoções | algo sai do site |
| `misc` | (não aparece) | CI, teste, refatoração sem efeito visível, ferramenta, documento interno |

Na dúvida entre `misc` e visível: "se a pessoa que visita lesse isso, entenderia o que ganhou?" Se dá para
escrever sem vocabulário de engenharia, é visível.

## Nome

`changelog.d/<slug-com-hifens>.<tipo>.md` — minúsculas e hífen, nunca número de PR. O slug não aparece.

## A voz

1. **Uma linha, uma ideia, verbo no presente**, até 220 caracteres (a catraca barra acima).
2. **O sujeito é o que a pessoa vê:** "A página de cada projeto…", "O site…", "Quem visita…". Nunca abra
   com verbo de commit (*Adiciona, Corrige, Implementa, Cria, Remove, Refatora, Atualiza, Ajusta*; nem em
   inglês): a catraca reprova.
3. **Benefício concreto.** "Mais rápido" só com o onde: "as páginas de projeto abrem sem esperar o banco".
4. **Correção: diga como funciona agora**, sem dramatizar a falha.
5. **Segurança: descreva a proteção, nunca a brecha.** Nada de como explorar.
6. **Texto puro:** sem crase de código, nome de arquivo, classe, biblioteca, variável, comando, `.py`,
   `settings` (a catraca reprova código); sem negrito, sem segundo parágrafo.
7. **Sem nome de cliente, pessoa ou dado de terceiro.**

## Certo × errado

| Errado | Certo |
|---|---|
| `Adiciona cache Redis nas páginas` | `As páginas abrem sem consultar o banco depois da primeira visita, e uma edição aparece na visita seguinte.` (`improvement`) |
| `Corrige o seletor de monitor` | `O seletor de monitor volta a trocar o formato da tela no celular.` (`bugfix`) |
| `CSP com nonce e Permissions-Policy` | `O site só executa o código que ele mesmo serve e nega câmera, microfone e localização a qualquer página.` (`security`) |
| `Banner de cookies LGPD` | `Quem visita escolhe se quer ser contado nas estatísticas, e pode mudar de ideia a qualquer momento.` (`security`) |
| `Refatora os seletores` | `misc` |

## Vários assuntos

Um fragmento por assunto que a pessoa perceberia. Correções que só fazem sentido juntas cabem num item.

## Conferir

```bash
.venv/bin/python scripts/ci/changelog_lint.py                     # os fragmentos
.venv/bin/python scripts/ci/changelog_lint.py --base origin/main  # e a presença na branch
```
O `CHANGELOG.md` é gerado pelo towncrier no `/release`: nunca se edita à mão.
