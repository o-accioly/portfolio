# Regra — Repositório público: segurança e desempenho como padrão

Este repositório é público e é a vitrine do autor. Duas consequências valem em toda mudança:

1. **Quem lê procura falha.** Tudo que entra é lido por alguém tentando achar um segredo, um dado de
   terceiro ou uma porta aberta. Não existe "só um teste", "só um print" ou "corrijo depois".
2. **Quem lê avalia o trabalho.** O código é amostra: a boa prática é sempre, não quando dá tempo.

Por isso **segurança e desempenho são revisados em toda mudança de código** (`/audit`, nível N1 ou N2), e o
`scripts/ci/check_diff.py` roda antes de todo commit e em todo PR.

## Nunca entra no git

- Segredo de qualquer tipo: chave, token, senha, DSN com senha, `.env` (só `.env.example`, com nomes e sem
  valores). Configuração vem do ambiente (Dokploy em produção).
- Dado de terceiro: nome, e-mail, telefone, CPF, CNPJ, endereço, print com dado real. O único documento
  público é o CNPJ da empresa do autor, que o site mostra de propósito. Print só de página pública ou de
  ambiente de demonstração.
- Detalhe de infraestrutura que ajuda um ataque: IP do servidor, ID de serviço do Dokploy, caminho real do
  admin de produção, nome de banco ou usuário de produção.
- Artefato: dump, banco, `.venv`, `staticfiles/`, `media/`, CSS gerado, capturas de revisão.

## O mínimo de cada camada

| Camada | Padrão |
|---|---|
| Entrada | Todo dado de fora é validado no servidor (tipo, tamanho, formato), inclusive JSON e WebSocket. |
| Saída | Autoescape sempre; `\|safe` e `mark_safe` só sobre conteúdo sanitizado por `nh3`, com o motivo na linha. |
| Navegador | CSP com nonce, sem `unsafe-inline` em script e estilo; `style=""` só com `--x`; sem handler inline; nada de CDN. |
| Acesso | Backstage nega por padrão, permissão por ação, auditoria em toda escrita, IDOR responde 404. |
| Redirect | Só depois de `url_has_allowed_host_and_scheme`. |
| Upload | Magic bytes, re-encode pelo Pillow, metadados removidos, limite de bytes e pixels, sem SVG. |
| Privacidade | Nada identifica a visita sem consentimento; IP só como hash com sal; retenção com expurgo. |
| Dependência | Faixa fechada em `requirements/`, `pip-audit` verde, sem biblioteca que duplica outra. |
| Erro | Nenhum traceback, caminho ou versão na resposta; Sentry sem PII. |

| Desempenho | Padrão |
|---|---|
| Banco | Página pública quente com zero consulta; a frio, contagem fixa (não cresce com os dados). |
| Cache | Toda projeção sob a versão que o sinal incrementa; edição aparece na requisição seguinte. |
| Estáticos | Hash no nome, `.br`/`.gz`, cache de um ano; `{% static %}` sempre. |
| Mídia | WebP/AVIF, `width`/`height`, lazy fora da primeira tela, vídeo com `poster` e sem `preload`. |
| JS e CSS | Módulos sem bloquear a renderização; animação em `transform`/`opacity`; movimento reduzido respeitado. |

## Quando a guarda reclama

Corrija. Se for falso positivo de verdade, a exceção vai em `scripts/ci/check_diff_allow.txt` (caminho,
regra e, quando a regra é larga, o trecho), com o motivo, e é citada no PR. Exceção sem motivo é recusada
pela própria guarda.

## Se algo vazou

Segredo commitado é segredo comprometido, mesmo que o commit seja apagado: **gire o segredo primeiro**,
depois limpe o histórico com o autor. Dado de terceiro: avise o autor na hora.
