---
name: template-conventions
description: 'Convenções de template do portfólio (Sala de Mixagem): cor só por token com light-dark(), vocabulário da mesa de theme/desk.css, comentário {# #} numa linha (nunca <!-- -->), style="" só com propriedade custom (--x) calculada no Python, script só de módulo ou com nonce, sem handler inline, ícone por {% icon %}, texto dos três idiomas vindo de content/, imagem leve com alt. Use ao criar ou editar .html em templates/, theme/ ou static/js/.'
allowed-tools: Read, Grep, Glob
---

# Templates (CONFIRA AO EDITAR .html, theme/ ou static/js/)

Fonte do sistema visual: **`DESIGN.md`** (mundo, tokens, regras nomeadas) e **`PRODUCT.md`**. Processo de
tela e checklist de revisão: `rules/frontend.md`, que carrega junto. Templates moram em `templates/<app>/`,
um diretório por app.

## 1. Cor é token, nunca hex

```django
{# certo #}  <div class="bg-well text-well-ink">
{# certo #}  .meter { background: var(--face-down); }   {# em theme/desk.css #}
{# ERRADO #} <div class="bg-[#1d2b33]">   <span class="dark:text-white">
```
Tema se resolve em `light-dark()` no token (A Regra do Token): variante `dark:` para cor que já tem token
não entra. Cor de tampa só carregando barramento (`data-bus` → `--cap`), ação (vermelho) ou sinal
(amarelo). Dentro do poço, só `well-*` (A Regra do Poço).

## 2. Peça antes de markup novo

Reuse o vocabulário da mesa de `theme/desk.css` (painel, sulco, poço, fita, legenda, lâmpada, medidor,
fader, tecla, patch bay — lista em `rules/frontend.md`). Peça repetida vira classe em `theme/desk.css` ou
numa folha de `theme/components/` da funcionalidade, nunca utilitário copiado em cinco lugares. Card com
sombra não existe neste mundo: divisão é sulco.

## 3. `style=""` só para propriedade custom calculada no servidor

```django
{# certo #}  <span class="lane-region" style="--left: {{ lane.left }}; --width: {{ lane.width }}">
{# ERRADO #} <span style="left: 12.5%; font-size: 30px">   <div style="view-transition-name: monitor">
```
Por quê, nas três camadas:
- **CSP.** `style-src` exige nonce; só `style-src-attr` aceita inline, e ele existe para isto: passar ao
  CSS um **número que vem do dado** (posição na trajetória, panorâmica do print, colunas da matriz). Regra
  visual fixa mora no CSS, onde o tema, o movimento reduzido e o responsivo a alcançam.
- **Número localizado.** O template localiza float (`12,5` em pt-BR) e o estilo quebra em silêncio
  (regra 5 do `CLAUDE.md`). O valor chega **pronto como string** do Python (`Shot.pan_css`, `left`,
  `width`); o template só interpola.
- **Quem consome.** A folha usa a variável com fallback (`var(--pan, 0%)`), então a página sem o atributo
  continua inteira.

O `scripts/ci/check_diff.py` reprova `style` com propriedade que não começa por `--` (regra `inline-style`).

## 4. Comentário

`{# uma linha #}` ou `{% comment %}…{% endcomment %}`. **Nunca** `<!-- -->` (vai para o HTML de quem
visita, num repositório que já é público) e nunca `{#` atravessando linhas (o Django não fecha e o texto
vaza na tela).

## 5. Script e interação

- JavaScript é módulo ES servido do próprio site: `<script type="module" src="{% static 'js/…' %}">`.
  Script inline só com `nonce="{{ csp_nonce }}"`; dado para o JS vai em `json_script` ou atributo `data-*`.
- **Sem handler inline** (`onclick=`, `onload=`…): a CSP bloqueia. Ligue o evento no módulo.
- JavaScript só acrescenta: a página renderiza, navega e lê sem ele. Estado em atributo (`aria-pressed`,
  `data-*`); movimento no CSS, dentro de `prefers-reduced-motion: no-preference`.
- O Tailwind varre `templates/` e `static/js/`, mas classe montada por concatenação (`'bg-' + cor`) não é
  compilada: escreva a classe inteira ou use CSS da peça.
- Nada de CDN, fonte ou ícone externo: a CSP é `default-src 'self'`.

## 6. Texto e ícone

- Texto visível vem do dicionário de `content/` (`{{ t.secao.chave }}`), nos três idiomas; nunca frase
  escrita no template.
- Ícone só por `{% icon "nome" size=20 %}` (templatetag `console`): SVG inline, mesma família de traço.
- URL por `{% url %}` e `{% static %}`; URL absoluta do site vem do contexto (`SITE_URL`).

## 7. Imagem e mídia

`<img>` com `alt` vindo do conteúdo (descreve a tela; nunca nome ou dado de pessoa), `width`/`height`
para não pular layout, `decoding="async"` e `loading="lazy"` fora da primeira tela, WebP/AVIF. Vídeo com
`preload="none"` ou `metadata`, `poster` e sem som automático. Print só de página pública ou demonstração.

## 8. Acessibilidade

Hierarquia de títulos sem pular nível, rótulo em todo controle, foco visível, alvo de toque ≥ 44 px,
contraste AA medido nos dois temas, `aria-*` coerente com o estado.

## 9. Antes de dizer que terminou

O checklist de `rules/frontend.md`: build do CSS, 1440 px e 390 px, claro e escuro, clicar o que mudou,
console limpo, `impeccable detect` nos arquivos tocados.
