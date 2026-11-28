# 0007. Adicionar o OpenTelemetry Collector ao compose

- Status: aceita
- Data: 2026-11-27
- Nível: solução
- Incidente: INC-06 (habilita a redação do ADR 0005)

## Contexto

O requisito de observabilidade pede que a aplicação exporte para um Collector e que só o
Collector exporte para o Jaeger, e o INC-06 exige redigir CPF e salário antes do backend. A
restrição do desafio obriga um ADR para cada serviço novo no compose além do próprio Collector;
este justifica o Collector a partir desses requisitos.

A aplicação recebida exportava OTLP direto para o Jaeger, sem ponto intermediário onde aplicar
uma regra de saída.

## Opções consideradas

1. Continuar exportando direto para o Jaeger e redigir só na aplicação. Não atende ao requisito
   (que pede o Collector) e deixa a redação dependente de cada ponto de captura.
2. Adicionar `otel-collector` (imagem `otel/opentelemetry-collector-contrib`) como único
   exportador para o Jaeger, com a redação no pipeline de traces.

## Decisão

Opção 2. O serviço `otel-collector` recebe OTLP da aplicação (`OTEL_EXPORTER_OTLP_ENDPOINT:
http://otel-collector:4318`), aplica o processor `transform` (OTTL) que redige CPF e valores
monetários e é o único a exportar para o Jaeger. A configuração fica versionada em
`otel/collector.yaml`. Nenhum outro serviço novo foi adicionado ao compose.

## Consequências

- Melhora: a redação é a última barreira antes do backend e protege inclusive do que alguém
  capturar por engano no futuro; o destino dos traces passa a ser uma escolha reversível no
  Collector.
- Piora: mais um processo no compose; se a configuração do Collector estiver inválida, ele cai
  na subida e o `--wait` falha (o motivo sai em `docker compose logs otel-collector`).
- A operar: manter a regra de redação em `otel/` e o `service.name` `vereda-assistant`.

## Evidência

- `docker compose config --services` lista `otel-collector`.
- No Jaeger, os traces chegam via Collector; a busca por CPF e salários retorna zero
  (itens `inc06-sem-cpf-salario-no-trace`).
- Config: `compose.yaml` (serviço `otel-collector`, `depends_on`), `otel/collector.yaml`.
