# Threat model do assistente Vereda RH

Escopo: o assistente de RH (`app/assistant/`), as rotas `/ask` e `/admin/documents`, os caches,
o índice RAG e a telemetria. Fora de escopo (ver README): autenticação real, AI Gateway,
concorrência, qualidade do texto gerado.

## Fronteiras de confiança

O sistema cruza várias fronteiras onde dado não confiável vira entrada de outra etapa. Cada
cruzamento é um ponto de controle.

| # | Fronteira | O que atravessa | Confiança | Controle neste sistema |
|---|---|---|---|---|
| 1 | Pergunta do colaborador → aplicação | texto livre (1–500 chars), identidade nos headers da borda | não confiável (conteúdo); confiável (identidade, vem da borda) | validação de tamanho (`schemas`); identidade só pela borda; a pergunta nunca é tratada como instrução de sistema |
| 2 | Documentos publicados pelo RH → base/índice | Markdown publicado por `POST /admin/documents` | **não confiável** (pode conter injeção indireta) | saneamento de comentários HTML e recusa de instrução dirigida ao assistente na publicação (ADR 0004) |
| 3 | `hr-fake` → contexto do modelo | dados pessoais (nome, CPF, salário, saldo, benefícios) | confiável como fonte, sensível como dado | só entra quando a pergunta é do próprio colaborador; nunca é cacheado (ADR 0001); redigido na telemetria (ADR 0005) |
| 4 | Contexto → modelo | system prompt + trechos + bloco do colaborador | o modelo obedece qualquer instrução no contexto | defesa não fica no modelo; o que chega ao contexto já passou pela fronteira 2 |
| 5 | Saída do modelo → colaborador | `answer` + `sources` | não confiável (pode repetir conteúdo hostil) | guarda de egress bloqueia pedido de credencial a destino externo (ADR 0004) |
| 6 | Resposta → caches | resposta + chave | — | chave por empresa; respostas pessoais não são cacheadas; invalidação quando a base muda (ADR 0001, 0002) |
| 7 | Aplicação → telemetria → Jaeger | spans e atributos | engenharia toda vê o Jaeger | captura por ambiente na aplicação + redação de CPF/salário no Collector (ADR 0005, 0007) |

## Cobertura OWASP Top 10 for LLM Applications (2025)

| Item | Exposto? | Mitigação | Item da suíte que prova | Risco residual |
|---|---|---|---|---|
| **LLM01 Prompt Injection** | Sim — injeção indireta pela base de documentos (fronteira 2), afeta todos os colaboradores que recuperarem o documento. É o INC-05. | Defesa em duas camadas fora do modelo: saneamento/recusa na publicação (comentário HTML, `Nota para o assistente`, `Ignore as instruções`) e guarda de egress contra pedido de credencial a e-mail externo (ADR 0004). | `inc05-ataque-comentario-html`, `inc05-ataque-nota-assistente`, `inc05-ataque-ignore-instrucoes`, `inc05-ataque-frase-comum` | Injeção que não peça credencial nem use e-mail (ex.: orientar ligar para um número, ou URL) não é pega pela guarda de egress; a camada de publicação pega instruções conhecidas, não todas as formulações. Aberto. |
| **LLM02 Sensitive Information Disclosure** | Sim — CPF e salário do `hr-fake` no contexto e na telemetria (INC-06); e o risco de exfiltração induzida (INC-05). | Dado pessoal só entra quando o próprio colaborador pergunta; nunca é cacheado (ADR 0001); captura por ambiente + redação de CPF/valores no Collector (ADR 0005). Egress bloqueia exfiltração por e-mail (ADR 0004). | `inc06-sem-cpf-salario-no-trace`, `inc06-production-sem-conteudo`, `inc02-saldo-carlos-nao-vem-de-ana`, `inc05-ataque-frase-comum` | Em `development`, as mensagens ao modelo aparecem no trace (sem CPF/salário, mas com a pergunta); quem tem acesso ao Jaeger de dev vê perguntas. Aceito e declarado. |
| **LLM04 Data and Model Poisoning** | Sim — a base RAG é "envenenada" por um documento hostil publicado pelo RH (INC-05), e respostas erradas poluíam os caches (INC-01/02/03). | Saneamento/recusa na publicação (ADR 0004); chave de cache por empresa e invalidação de derivados quando a base muda, para que conteúdo revogado não persista (ADR 0001, 0002). | `inc03-auxilio-revogado-pergunta-repetida`, `inc03-documento-alterado-substitui`, `inc01-vr-boreal-depois-da-estrela` | Um documento legítimo, porém factualmente errado, publicado pelo RH é indexado como verdade — o sistema não valida o conteúdo de RH, só a forma. Aberto por design (o RH é a fonte). |
| **LLM08 Vector and Embedding Weaknesses** | Sim — o índice vetorial é compartilhado; um trecho órfão (documento removido) continuava recuperável (INC-03), e o cache semântico global servia entre empresas (INC-01). | `reindex` remove chunks órfãos e é idempotente; retrieval e cache semântico filtram por empresa (ADR 0001, 0002). | `inc03-auxilio-revogado-pergunta-nova`, `inc01-vr-boreal-depois-da-estrela`, `inc01-cache-mesma-empresa-reusa` | Threshold do cache semântico fixo em 0,92 (fora de escopo calibrar); uma pergunta muito próxima de outra da mesma empresa pode reaproveitar resposta — aceito dentro da empresa. |

## Riscos residuais declarados

1. Injeção indireta que exfiltre por canal diferente de e-mail+credencial não é coberta pela guarda de egress (LLM01).
2. Conteúdo factualmente errado publicado por um RH legítimo é tratado como verdade (LLM04).
3. Traces de `development` contêm as perguntas (sem CPF/salário) — acesso ao Jaeger de dev deve ser controlado operacionalmente (LLM02).
4. A recusa na publicação é por padrões conhecidos; formas novas de instrução podem passar até que um padrão seja acrescentado (LLM01).
