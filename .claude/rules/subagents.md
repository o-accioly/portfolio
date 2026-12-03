# Regra — Subagents e delegação

## Quem revisa o quê

O `/audit` escolhe o painel pelo diff: `security-reviewer` e `perf-analyzer` em toda mudança de código, e a
revisão de interface (`impeccable`) quando há template, CSS, JS ou imagem. Ao editar, as skills de
convenção valem pelo path: `model-conventions` (models, migrações, seed, sinais), `view-conventions`
(views, URLs, consumers, middleware), `template-conventions` (templates, `theme/`, `static/js/`),
`testing-guide` (testes) e `towncrier-fragment` (`changelog.d/`).

## Como delegar

1. **A próxima ação depende do resultado?** (explorar antes de planejar, ler o laudo antes de decidir)
   Então espere por ele. No app desktop o agent sempre roda em background: encerre o turno e espere a
   notificação. Nunca refaça inline a exploração delegada: é pagar duas vezes. Revisor rodando enquanto
   você escreve teste pode seguir em paralelo.
2. **Quanto delegar:**

   | Situação | Delegação |
   |---|---|
   | Arquivo ou símbolo já nomeado, resposta num `grep` | nenhuma: inline |
   | Uma pergunta em área conhecida | 1 `Explore` |
   | Comparar 2 a 4 áreas, "onde isso é usado" em superfície ampla | 2 a 4 `Explore` na mesma mensagem |
   | App inteiro, port de módulo de outro repositório | `Plan` + `Explore` em paralelo |

   Três leituras seguidas sem edição no meio: a exploração já devia ter ido para um subagent.
3. **O prompt tem quatro partes**, porque o subagent não vê esta conversa, as skills carregadas nem a
   memória: **objetivo** (a pergunta exata) · **formato de saída com teto** ("tabela `caminho:linha`, máx.
   40 linhas, sem prosa") · **onde procurar** · **fora de escopo** (o que o vizinho cobre, e "NÃO edite
   nada"). Retorno longo e vago é defeito do prompt.
4. **Não delegue** quando o passo seguinte precisa da saída inteira; quando são fases da mesma mudança;
   quando dois agents escreveriam no mesmo arquivo (sem `isolation: "worktree"`); na mudança pequena; e no
   teste de tela no navegador. Retomar um agent com `SendMessage` sai mais barato que abrir outro.
5. **Revisor recebe o diff, não a defesa.** Passe o comando de diff e o foco; a justificativa de quem
   escreveu enviesa o laudo.

## De onde vêm hooks, skills e agents

No app desktop os **hooks rodam da worktree da sessão** quando o checkout principal ainda não os tem, mas
as **skills e os agents do projeto são lidos do checkout principal**, no início da sessão. Skill ou agent
criado ou editado na worktree não existe para a sessão até o PR ser mergeado e o checkout principal
sincronizado. Agent que não resolve pelo nome: rode um `general-purpose` mandando ler
`.claude/agents/<nome>.md` da worktree e seguir o que está lá.
