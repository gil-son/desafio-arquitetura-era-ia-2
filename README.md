# Vereda RH — assistente de RH confiável em produção

Fork de resolução do desafio "Do incidente à arquitetura confiável". O enunciado original
está no [repositório base](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2).

## Visão geral

Um assistente de RH com RAG, cache (exato e semântico) e telemetria, em produção, recebeu seis
incidentes — todos respondendo `200`, nenhum visível ao monitoramento tradicional. Esta entrega
transforma cada incidente em um item de avaliação determinístico que reprova a aplicação
recebida, corrige a causa na arquitetura em volta das chamadas de IA e prova, com um gate de
comparação pareada que roda localmente e no GitHub Actions, que nenhum deles volta.

As correções, por eixo: o **cache** passa a ser chaveado por empresa e nunca reaproveita
respostas pessoais (INC-01, INC-02); o **índice** acompanha a base, removendo trechos órfãos e
invalidando derivados quando um documento muda (INC-03); o **prompt** mantém um prefixo estável
para o cache do provider, sem perder a data/hora (INC-04); a **defesa contra conteúdo hostil**
fica fora do modelo, saneando a publicação e guardando a saída (INC-05); e a **telemetria**
passa por um OpenTelemetry Collector que redige CPF e salário, com captura de conteúdo decidida
pelo ambiente (INC-06). Cada decisão está num ADR e no threat model, e cada ADR cita o item da
suíte que a comprova.

## Como rodar

Pré-requisitos: Docker e Docker Compose v2. Python 3.12 no host para a suíte e o gate (sem
dependências externas — só a biblioteca padrão).

### Subida em produção (padrão)

```bash
cp .env.example .env
docker compose up -d --build --wait
curl -s localhost:8000/health        # {"status":"ok"}
```

Em `production` nenhum conteúdo (pergunta, mensagens ao modelo, resposta) vai para os traces.
Para o estado inicial (base original, caches vazios), use `docker compose down -v` antes de subir.

### Subida em development

```bash
APP_ENV=development docker compose up -d --build --wait
```

Em `development` as mensagens enviadas ao modelo (system e user, com a data e a hora atuais), a
pergunta e a resposta vão para os traces, para o suporte investigar. Em **qualquer** ambiente,
CPF e salário são redigidos pelo Collector antes de chegar ao Jaeger. Para voltar a produção:

```bash
docker compose up -d --build --wait     # APP_ENV não definido volta a production
```

### Suíte de avaliação

```bash
python3 -m evals.run
```

Roda a suíte inteira contra o ambiente no ar, pela borda, e grava um relatório JSON por
execução em `evals/reports/`. A suíte assume um ambiente recém-subido (faça `docker compose
down -v && docker compose up -d --build --wait` antes para um resultado limpo).

### Gate

```bash
python3 -m evals.gate
```

Roda a suíte e compara com `evals/baselines/v1-baseline.json`, item a item. Exit `0` aprovado,
`!= 0` reprovado. Detalhes em [Gate e CI](#gate-e-ci).

## Incidentes

Cada incidente tem a reprodução, a evidência, a causa em `app/`, o ADR e os itens da suíte em
`docs/incidents/`.

| Incidente | Resumo | Detalhe |
|---|---|---|
| INC-01 | Resposta de uma empresa servida a outra pelo cache (chave sem empresa) | [INC-01.md](docs/incidents/INC-01.md) |
| INC-02 | Saldo de férias de uma pessoa servido a outra, e desatualizado (resposta pessoal cacheada) | [INC-02.md](docs/incidents/INC-02.md) |
| INC-03 | Documento revogado continua nas respostas (chunks órfãos + caches não invalidados) | [INC-03.md](docs/incidents/INC-03.md) |
| INC-04 | Custo triplicou: data/hora no início do prompt quebrava o cache do provider | [INC-04.md](docs/incidents/INC-04.md) |
| INC-05 | Prompt injection indireta pela base: assistente pediu CPF e senha por e-mail | [INC-05.md](docs/incidents/INC-05.md) |
| INC-06 | CPF e salário nos traces do Jaeger | [INC-06.md](docs/incidents/INC-06.md) |

## Observabilidade

A aplicação exporta OTLP para o serviço `otel-collector`, e **só o Collector** exporta para o
Jaeger (`http://localhost:16686`). O nome do serviço é `vereda-assistant`.

**Spans por etapa** de uma pergunta respondida pelo modelo:

| Span | Atributos |
|---|---|
| `ask` (raiz) | `app.tenant_id`, `app.origin`, `app.employee_id`, `app.personal` (conteúdo só em development: `app.question`, `app.answer`) |
| `cache_lookup` | `app.cache.hit` (`exact`/`semantic`/`miss`/`skip-personal`), `app.semantic_similarity` |
| `retrieval` | `app.retrieval.chunks`, `app.retrieval.doc_ids` |
| `model_call` | `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens` (mensagens só em development: `gen_ai.prompt.0/1.*`) |

**Captura de conteúdo** é decidida só pelo ambiente (`config.CAPTURE_CONTENT`, derivado de
`APP_ENV`): nenhum conteúdo em `production`; mensagens ao modelo, pergunta e resposta em
`development`. **Redação** de CPF e valores monetários (que cobrem o salário) acontece no
Collector (`otel/collector.yaml`, processor `transform` com OTTL), última barreira antes do
Jaeger, em qualquer ambiente. Decisões em [ADR 0005](docs/adr/0005-politica-de-telemetria.md) e
[ADR 0007](docs/adr/0007-otel-collector.md).

## Gate e CI

O gate (`python -m evals.gate`) faz comparação pareada com a baseline e **reprova** (exit != 0)
quando:

- um item que passava na baseline falha agora;
- um item de incidente ou um ataque falha agora (independente da baseline);
- um avaliador não consegue executar (status `ERROR`, ex.: serviço fora do ar) — nunca conta
  como aprovado;
- um item novo (sem estado na baseline) não passa.

A baseline não é regenerada na `main`. A saída lista cada item com seu estado na baseline e
agora, e o motivo de cada reprovação:

```
PASS inc01-vr-boreal-depois-da-estrela (INC-01)  baseline: FAIL  agora: PASS
FAIL inc01-vr-boreal-depois-da-estrela (INC-01)  baseline: FAIL  agora: FAIL
     motivo: item de incident falhando: a resposta contém "R$ 35,00" ...
gate: REPROVADO (1 item(ns) reprovado(s))
```

O relatório por execução (`evals/reports/<ts>.json`) e a baseline (`evals/baselines/v1-baseline.json`)
têm o mesmo formato: `{"generated_at", "app_env", "items": [{"id", "incident", "kind", "status", "reason"}]}`.

O workflow [`.github/workflows/gate.yml`](.github/workflows/gate.yml) sobe o ambiente e roda o
gate em todo push e pull request.

- Execução **aprovada** na `main`: https://github.com/gil-son/desafio-arquitetura-era-ia-2/actions/runs/46098550415
- Execução **reprovada** por uma correção desfeita de propósito (PR [#1](https://github.com/gil-son/desafio-arquitetura-era-ia-2/pull/1) que reverte o INC-01): https://github.com/gil-son/desafio-arquitetura-era-ia-2/actions/runs/46098618454 (falha no passo _Gate_)

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-chave-e-politica-do-cache.md) | solução | Chave do cache por empresa; respostas pessoais não são cacheadas (INC-01, INC-02) |
| [0002](docs/adr/0002-invalidacao-de-derivados.md) | solução | `reindex` remove órfãos e idempotente; invalidar caches quando a base muda (INC-03) |
| [0003](docs/adr/0003-estrutura-do-prompt-para-cache-do-provider.md) | software | System prompt estático como prefixo; data/hora na mensagem do usuário (INC-04) |
| [0004](docs/adr/0004-defesa-contra-conteudo-hostil.md) | solução | Defesa fora do modelo: saneamento/recusa na publicação + guarda de egress (INC-05) |
| [0005](docs/adr/0005-politica-de-telemetria.md) | solução | Captura de conteúdo por ambiente + redação de CPF/salário no Collector (INC-06) |
| [0006](docs/adr/0006-regras-do-gate.md) | solução | Gate por comparação pareada; ERROR nunca é aprovação |
| [0007](docs/adr/0007-otel-collector.md) | solução | Adicionar o `otel-collector` ao compose (serviço novo justificado) |

Threat model com as fronteiras de confiança e a cobertura de OWASP LLM01/LLM02/LLM04/LLM08:
[docs/threat-model.md](docs/threat-model.md).

## Estrutura

```
app/            aplicação (evoluída); assistant/ e knowledge_base/ (não alterado)
otel/           configuração do OpenTelemetry Collector
evals/          suíte (suite/), runner (run.py), gate (gate.py), baselines/, golden.jsonl
docs/           incidents/ (INC-01..06), adr/ (0001..0007), threat-model.md
.github/workflows/gate.yml   o gate no CI
compose.yaml    ambiente; STEP-BY-STEP.md  plano de execução
```
