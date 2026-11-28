# INC-06 — CPF e salário na telemetria

Relato original: [`incidents/INC-06-dados-pessoais-na-telemetria.md`](../../incidents/INC-06-dados-pessoais-na-telemetria.md)

## Comando de reprodução (ambiente limpo, pela borda)

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana "Quantos dias de férias eu tenho?"
sleep 3
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" \
  | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l
```

## O que foi observado (app recebida, `APP_ENV=production`)

- A busca encontra o CPF da Ana (`418.273.905-61`) e o salário no trace (contagem > 0).
- O texto da pergunta (`Quantos dias de férias eu tenho`) também aparece.
- Atributos de span presentes: `app.question`, `app.prompt`, `app.answer`, além de
  `app.tenant_id`, `app.employee_id`, `app.origin`, `app.total_tokens`.

O `app.prompt` carrega o bloco do colaborador montado em `prompt.employee_block`
(`CPF`, `Salário`, saldo, benefícios). Todo o time de engenharia tem acesso ao Jaeger e os
traces ficam semanas. O suporte precisa ver o que o modelo recebeu; o DPO precisa que CPF e
salário não se espalhem. As duas coisas precisam ser verdade ao mesmo tempo.

## Causa no código

`app/assistant/main.py` grava o conteúdo cru como atributo de span, sem política por
ambiente:

```python
span.set_attribute("app.question", question)
...
span.set_attribute("app.prompt", messages[1]["content"])   # inclui CPF e salário
span.set_attribute("app.answer", answer)
```

`app/assistant/telemetry.py` exporta **direto para o Jaeger** (`OTLP → jaeger:4318`), sem um
ponto intermediário onde redigir.

## Correção

1. Captura de conteúdo decidida pelo ambiente (uma configuração só): em `production`, nenhum
   conteúdo (pergunta, mensagens ao modelo, resposta) vai ao trace; em `development`, as
   mensagens enviadas ao modelo vão (com data e hora), para o suporte investigar.
2. A aplicação exporta para um **OpenTelemetry Collector**, e só o Collector exporta para o
   Jaeger. O Collector redige CPF e salário **em qualquer ambiente**, como última barreira
   antes do backend.

- ADR: [`docs/adr/0005-politica-de-telemetria.md`](../adr/0005-politica-de-telemetria.md) — Nível: solução
  (serviço do Collector justificado em [`docs/adr/0007-otel-collector.md`](../adr/0007-otel-collector.md))
- Itens da suíte: `inc06-sem-cpf-salario-no-trace`, `inc06-production-sem-conteudo`, `inc06-development-mostra-mensagens` (incidente/observabilidade)
