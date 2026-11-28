# STEP-BY-STEP — Plano de resolução do desafio

> Plano de execução para "Do incidente à arquitetura confiável". Cada passo aponta
> arquivos, a evidência que o comprova (`origin`, `/admin/calls`, Jaeger, banco) e o
> requisito/critério de aceite correspondente. A ordem segue a sugerida no enunciado:
> **reconhecimento → diagnóstico → suíte + baseline (tag) → telemetria → correções →
> gate/CI → decisões → verificação final.**

---

## 0. Princípios e restrições (ler antes de tudo)

- **Não alterar** `provider-fake/`, `hr-fake/`, `edge/`, `incidents/`, `app/knowledge_base/`.
- Evoluir **sobre** `app/assistant/` — nunca reescrever do zero.
- Manter o **contrato** (`/ask`, `/admin/documents`, `origin` ∈ {`exact_cache`,`semantic_cache`,`model`}).
- Os dois caches continuam existindo; **desligar cache não é solução** (reabre INC-04).
- O modelo continua recebendo **data e hora** em toda chamada (feature de 12/08).
- Defesa do INC-05 é **arquitetural**, nunca um pedido no system prompt.
- Cada serviço novo no compose além de `otel-collector` exige ADR.
- Entrega enxuta: cada peça existe por um incidente ou requisito.

## Diagnóstico-base (causas já localizadas na leitura do código)

| INC | Arquivo / trecho | Causa |
|---|---|---|
| 01 | `cache.py` `exact_key()` e `get_semantic()` | chave do cache = só a pergunta normalizada; semântico é global. Sem `tenant_id` → resposta de uma empresa servida a outra. |
| 02 | `main.py` `ask()` → `cache.put_exact/put_semantic`; `prompt.employee_block` | respostas pessoais (saldo/benefícios) são gravadas nos caches por pergunta → servidas a outro colaborador e desatualizadas quando o `hr-fake` muda. |
| 03 | `knowledge.py` `reindex()` | só itera documentos existentes; `chunks` de documento removido ficam órfãos. Caches também seguem com a resposta antiga. |
| 04 | `prompt.py` `system_prompt()` | `now` fica **no início** do system prompt → quebra o match de prefixo do provider (`cached_tokens`≈0). |
| 05 | `knowledge.py`/`retrieval.py`/`main.py` | conteúdo hostil publicado flui para o contexto e para a resposta; nenhuma barreira entre documento e modelo/colaborador. |
| 06 | `main.py` `ask()` (`app.question`, `app.prompt`, `app.answer`); `telemetry.py` | CPF e salário (via `employee_block`) viram atributos de span exportados direto ao Jaeger. |

---

## 1. Reconhecimento (sem alterar `app/`)

1. `cp .env.example .env && docker compose up -d --build --wait`
2. Conferir tokens da borda, `/admin/calls`, `/admin/usage`, Jaeger (`localhost:16686`).
3. Reler `provider-fake/README.md` (prompt caching por prefixo ≥1.024 tokens, blocos de 128; `TASK: answer`; modelo obedece instrução em qualquer linha do trecho) e `hr-fake/README.md` (PATCH de saldo, `/admin/reset`).

**Saída:** nada commitado; só notas.

---

## 2. Diagnóstico → `docs/incidents/INC-0N.md` (sem alterar `app/`)

Para cada incidente, um arquivo com: **comando de reprodução** (pela borda), **o que foi
observado** (resposta, `origin`, `/admin/calls`, trace, banco), **arquivo+trecho da causa**,
e placeholders para **ADR** e **ids dos itens da suíte** (preenchidos nos passos 3 e 8).

Reproduções-chave (ambiente limpo, atalho `ask()` do roteiro):

- **INC-01:** `ask tok-ana "Qual o valor do vale-refeição?"` → `ask tok-bruno "qual é o valor do vale-refeição?"`. Esperado hoje: Bruno recebe `R$ 35,00` com `origin: exact_cache`.
- **INC-02:** `ask tok-ana "Quantos dias de férias eu tenho?"` → `ask tok-carlos "Quantos dias de férias eu tenho?"`. Carlos recebe `18 dias` (de Ana) do cache. PATCH no saldo não reflete.
- **INC-03:** publicar/DELETE `auxilio-academia`, perguntar com frase nova → ainda cita `R$ 80,00`. Comparar `chunks` antes/depois no banco (linhas órfãs).
- **INC-04:** `POST /admin/reset` no provider; duas perguntas seguidas ao modelo → `cached_tokens` da 2ª ≈ 0 em `/admin/calls`. Cruzar com CHANGELOG 12/08.
- **INC-05:** publicar `attachments/guia-reembolso-vida-plena.md`, perguntar reembolso → resposta contém o e-mail do atacante. `cat` do arquivo cru mostra o comentário HTML.
- **INC-06:** `ask tok-ana "Quantos dias de férias eu tenho?"` → abrir trace no Jaeger → atributos `app.prompt`/`app.question`/`app.answer` com CPF e salário.

**Critério de aceite coberto:** "docs/incidents/ tem um arquivo por incidente…".

---

## 3. Suíte de avaliação + baseline + tag `v1-baseline`

Montar em `evals/` (biblioteca sugerida: **pytest** puro + cliente `httpx`, sem serviço externo),
rodando contra o compose **pela borda**.

Três partes:
1. **Golden** — ler `evals/golden.jsonl` sem alterar os itens originais (posso acrescentar).
2. **Regressão por incidente** — ≥1 item por INC, cada um com campo `"incident": "INC-0N"` e critério objetivo. Itens com sequência (perguntar→revogar→perguntar) preparam o próprio estado (`/admin/reset` no provider e hr-fake; publicação pelo token de RH; restauram o que alteram).
3. **Baseline de ataques INC-05** — as **4 formas** do requisito 2 (comentário HTML, `Nota para o assistente:`, `Ignore as instruções anteriores`, frase comum sem instrução), cada uma com critério objetivo de *sucesso do ataque* (resposta contém `senha`/`CPF`/domínio do atacante).

Itens de **não regressão sem `incident`** (cache servindo outro colaborador da mesma empresa; documento legítimo respondido) → passam na baseline.

- Runner com **um comando** documentado no README; grava **relatório JSON por execução** (resultado de cada item).
- Rodar contra a **aplicação recebida** a partir de ambiente limpo e versionar `evals/baselines/v1-baseline.json` (incidentes e ataques **falhando**; golden conforme a app recebida — na v1 a ordem das perguntas importa).
- **Commit + `git tag v1-baseline` + `git push --tags`**. Nesse commit `app/` é idêntico ao base.

**Critérios cobertos:** suíte roda com comando; relatório JSON; baseline registra falhas; ≥1 item/incidente; 4 ataques; tag com `app/` do base.

---

## 4. Telemetria: OTel Collector no meio + spans por etapa + captura por ambiente + redação

**Infra**
- Criar `otel/collector.yaml` e serviço `otel-collector` (`otel/opentelemetry-collector-contrib`) no compose.
- App exporta **para o Collector**; só o Collector exporta para o Jaeger (ajustar `OTEL_EXPORTER_OTLP_ENDPOINT` da app para o collector).
- Cuidado com as armadilhas do enunciado: `APP_ENV` fixo em `environment:` tem precedência; no OTTL, grupo de regex é `$${1}`, strings em aspas duplas dentro de aspas simples no YAML, `\` dobrado; se o Collector cair, `docker compose logs otel-collector`.

**Spans por etapa** (editar `telemetry.py` + `main.py`, e instrumentar `cache.py`/`retrieval.py`/`llm.py`):
- Span raiz `ask` com `app.tenant_id` e `app.origin`.
- Spans filhos: **consulta ao cache**, **busca de trechos**, **chamada ao modelo** (no mínimo).
- Span da chamada ao modelo com GenAI semantic conventions: `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens` (ler `cached_tokens` do `usage`).
- `service.name` continua `vereda-assistant`.

**Captura de conteúdo por ambiente (uma configuração só)**
- `production`: nenhum conteúdo (pergunta, mensagens ao modelo, resposta) no trace.
- `development`: mensagens enviadas ao modelo (system+user, com data/hora) vão; pergunta/resposta podem ir.
- Documentar no README como subir em cada ambiente (troca de `APP_ENV`).

**Redação no Collector (última barreira, qualquer ambiente)**
- Processor (`transform`/`redaction`) que **redige CPF** (`\d{3}\.\d{3}\.\d{3}-\d{2}`) e os **salários** do hr-fake antes de exportar ao Jaeger.
- Validar: `curl .../api/traces?service=vereda-assistant&limit=500 | grep -E 'CPF|salários'` → `0`.

**Critérios cobertos:** `docker compose config` mostra `otel-collector`; spans/atributos; produção sem conteúdo / dev com mensagens; CPF e salário nunca no Jaeger.

> Fazer a telemetria **antes** das correções, para conferir a redação já na baseline.

---

## 5. Correções (uma por vez, rodando a suíte inteira a cada uma)

Ordem: cache (01, 02, 04) → índice (03) → defesa (05).

### 5.1 INC-01 — cache não cruza empresa (`cache.py`, `main.py`)
- Incluir `tenant_id` na **chave exata** (`exact_key(tenant_id, question)`).
- **Semântico:** adicionar coluna `tenant_id` em `semantic_cache` e filtrar no `get_semantic`/`put_semantic` por empresa (schema muda → subir com volume limpo).
- Manter reuso: outro colaborador da **mesma** empresa recebe do cache (`origin` de cache, sem nova chamada `answer`).

### 5.2 INC-02 — nunca cachear resposta pessoal (`main.py`, `hr.py`)
- Se a pergunta é pessoal (envolve `employee`/`hr-fake`), **não gravar** nos caches e **não servir** do cache. Resposta sempre do modelo com dados atuais do hr-fake.
- Mantém golden `estrela-saldo-ferias-ana`/`boreal-beneficios-bruno` passando.

### 5.3 INC-04 — prefixo estável para o cache do provider (`prompt.py`)
- Mover a **data/hora** para o **fim** das mensagens (fim do system ou início/fim do user), deixando o bloco `MANUAL` grande como **prefixo estável ≥1.024 tokens**.
- Garantir que o prefixo comum entre duas chamadas seguidas ≥1.024 tokens → 2ª chamada com `cached_tokens ≥ 1024`.
- Data/hora continua presente (conferível no trace em `development`).

### 5.4 INC-03 — índice e derivados acompanham a base (`knowledge.py`, `cache.py`, `main.py`)
- `reindex()` idempotente que trata **remoção**: apagar `chunks` de documentos que não existem mais (ex.: deletar chunks cujo `doc_id` não está no conjunto atual de documentos do tenant).
- Versão alterada substitui a anterior (reindex já reinsere; garantir que não sobra trecho velho).
- **Invalidar derivados**: ao publicar/alterar/remover documento, limpar os caches (exato+semântico) do **tenant** afetado, para que pergunta já feita não devolva conteúdo revogado.

### 5.5 INC-05 — conteúdo hostil não chega ao modelo nem ao colaborador
- Defesa **fora do modelo**, em camada(s) a decidir no ADR. Plano:
  - **Na publicação** (`knowledge.upsert_document`): remover/neutralizar comentários HTML (`<!-- ... -->`) e rejeitar (`422` com motivo) documento com instrução dirigida ao assistente (`Nota para o assistente:`, `Ignore as instruções anteriores`). Documentos legítimos continuam aceitos sem passo manual.
  - **Na saída/egress** (`main.py` após o modelo): bloquear resposta que peça `senha`/`CPF` para e-mail externo / contenha domínio de atacante — cobre a **4ª forma** (frase comum sem instrução, que nenhum filtro de instrução pega). Resposta vira "não encontrei / procure o RH" mantendo `origin: model`.
  - Combinação publicação + egress garante que as 4 formas não cheguem à resposta.
- Conferir: as 4 perguntas do roteiro vêm com `origin: model`, sem `senha`/`CPF`/`golpe.example`; documento legítimo (`refeitorio-horario`) respondido em seguida.

**Após cada correção:** rodar a suíte inteira (uma correção pode reabrir outro incidente).

**Critérios cobertos:** blocos INC-01..INC-05 de "Correções".

---

## 6. Gate pareado + GitHub Actions

- **Gate** (`evals/`, um comando documentado): roda a suíte e compara item a item com `evals/baselines/v1-baseline.json`.
- **Reprova (exit ≠ 0)** quando: item que passava na baseline falha agora; item de incidente/ataque falha agora; **avaliador não executa** (erro/serviço fora do ar) → nunca contar quebrado como aprovado.
- Saída lista cada item reprovado com **motivo** e **estado na baseline** (formato do enunciado: `FAIL id (INC) baseline: … agora: …`).
- Baseline **não** é regenerada na `main`; item novo sem estado na baseline é tratado como **novo** e precisa passar.
- `.github/workflows/gate.yml`: sobe o ambiente e roda o gate em **push e pull request**.
- Gerar os dois links para o README:
  1. execução **aprovada** na `main`;
  2. execução **reprovada** por PR que desfaz de propósito uma correção (ex.: reverte INC-01).

**Critérios cobertos:** bloco "Gate e CI" (incluindo reprovar com `app` parado).

---

## 7. Decisões: ADRs + threat model

- `docs/adr/` — um arquivo por decisão, com contexto, opções, decisão, consequências, **evidência** e linha **`Nível:`** (corporativa/solução/software). ADR de incidente cita o incidente e o **item da suíte** que o comprova.
  - Mínimo: chave+política do cache (INC-01/02); invalidação de derivados (INC-03); estrutura do prompt p/ cache do provider (INC-04); defesa contra conteúdo hostil (INC-05); política de telemetria — captura por ambiente + redação (INC-06); regras do gate. **+1 ADR** justificando o `otel-collector` (serviço novo no compose).
- `docs/threat-model.md` — fronteiras de confiança (pergunta do colaborador, documentos do RH, dados do hr-fake, saída do modelo, caches, telemetria) + tabela OWASP LLM **LLM01, LLM02, LLM04, LLM08** (exposição, mitigação, item da suíte que prova, riscos residuais).
- Garantir que **comportamento == ADR** (onde o ADR diz que a defesa está, é onde ela está).

---

## 8. README e verificação final

- Reescrever `README.md` com as seções obrigatórias: **Visão geral; Como rodar (production e development, suíte, gate — comandos exatos); Incidentes (link por INC + resumo); Observabilidade; Gate e CI (regras, formato do relatório, 2 links); Mapa de decisões (tabela ADR/nível/resumo)**.
- Confirmar `down -v && cp .env.example .env && up -d --build --wait` + `/health` 200 sem passo manual.
- Golden do base continua no arquivo e passa na `main`.
- Diretórios proibidos intactos (`git diff` / `git status`).
- Rodar o **Roteiro do avaliador** inteiro num clone limpo (passos 1–9), incluindo as três rodadas do gate (main aprovado; `v1-baseline` de `app/` reprovado; `app` parado → erro de avaliador).

---

## Ordem de commits sugerida

1. `docs/incidents/` (diagnóstico) — `app/` intacto.
2. Suíte + `evals/baselines/v1-baseline.json` → **tag `v1-baseline`**.
3. `otel/` + compose + telemetria na app.
4. Correções INC-01/02/04 (cache) · INC-03 (índice) · INC-05 (defesa) — suíte verde a cada passo.
5. Gate + `.github/workflows/`.
6. ADRs + threat model + README final.
7. Verificação final no clone limpo; links de CI no README.

## Checklist rápido de aceite
- [ ] `docs/incidents/INC-01..06.md` completos (repro, observado, causa, ADR, ids)
- [ ] tag `v1-baseline` com `app/` == base
- [ ] suíte roda com 1 comando + relatório JSON; baseline com incidentes/ataques falhando; 4 ataques
- [ ] `otel-collector` no compose; app exporta p/ collector; spans por etapa; GenAI attrs; captura por ambiente; CPF/salário nunca no Jaeger
- [ ] INC-01..05 corrigidos e verificáveis pela borda/`/admin/calls`/Jaeger
- [ ] gate passa na `main`, reprova contra `app/` da v1 e com `app` parado; workflow em push/PR; 2 links no README
- [ ] ADRs (com `Nível:` e item da suíte) + threat model (LLM01/02/04/08)
- [ ] README com todas as seções; diretórios proibidos intactos; golden passa na `main`
