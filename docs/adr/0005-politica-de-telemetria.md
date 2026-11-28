# 0005. Política de telemetria: captura por ambiente e redação no Collector

- Status: aceita
- Data: 2026-11-27
- Nível: solução
- Incidente: INC-06

## Contexto

A resposta do assistente passa por etapas (cache, busca, chamada ao modelo), e a falha mora
quase sempre numa etapa intermediária. O suporte precisa ver o que o assistente recebeu; o DPO
precisa que CPF e salário não se espalhem. No código recebido, `main.ask` gravava a pergunta,
o prompt (que inclui o bloco do colaborador com CPF e salário) e a resposta como atributos de
span, e a aplicação exportava direto para o Jaeger. Medido no INC-06: CPF (`418.273.905-61`) e
salário apareciam nos traces de produção, que todo o time de engenharia acessa e que ficam
semanas.

Instrumentação é feita uma vez, num padrão aberto; o destino é reversível e o Collector é o
ponto onde se decide o que sai.

## Opções consideradas

1. Parar de capturar conteúdo. Protege o dado, cega o suporte.
2. Redigir só na aplicação. Protege o que a aplicação lembrar de redigir; não protege o que
   alguém capturar por engano amanhã.
3. Captura decidida pelo ambiente na aplicação **e** redação de CPF/salário no Collector.

## Decisão

Opção 3, com duas responsabilidades separadas:

- **Aplicação decide o que capturar, pelo ambiente** (`config.CAPTURE_CONTENT`, derivado de
  `APP_ENV`): em `production`, nenhum conteúdo (pergunta, mensagens ao modelo, resposta) vira
  atributo de span; em `development`, as mensagens enviadas ao modelo (system e user, com a
  data/hora), a pergunta e a resposta vão, para o suporte investigar. Atributos não sensíveis
  (empresa, origem, tokens, GenAI conventions) vão sempre.
- **Collector é a última barreira** (`otel/collector.yaml`, processor `transform` com OTTL
  `replace_all_patterns`): redige CPF e valores monetários (que cobrem o salário do `hr-fake`)
  de qualquer atributo de span, em qualquer ambiente, mesmo que a aplicação capture por engano.
  Só o Collector exporta para o Jaeger (ver ADR 0007).

A redação de valores monetários também mascara valores de benefício nos traces de
`development`; aceitável, porque garante que nenhum salário vaze, inclusive de colaboradores
futuros com valores novos, sem depender de uma lista.

## Consequências

- Melhora: produção sem conteúdo; CPF e salário nunca chegam ao Jaeger; `development` mostra as
  mensagens ao modelo para o suporte.
- Piora: em `development`, valores monetários legítimos aparecem redigidos — perda pequena de
  contexto, troca consciente por garantia.
- A operar: o README documenta como subir em cada ambiente; a regra de redação vive em
  `otel/`, versionada.

## Evidência

- `inc06-sem-cpf-salario-no-trace`: busca por CPF e pelos salários em
  `localhost:16686/api/traces?service=vereda-assistant&limit=500` não encontra nada.
- `inc06-production-sem-conteudo`: o texto de uma pergunta não aparece no trace em produção.
- Em `development` (roteiro do README), as mensagens ao modelo aparecem com a data/hora, e a
  busca por CPF/salário continua dando zero (redação do Collector).
- Código/config: `app/assistant/config.py`, `app/assistant/main.py`, `app/assistant/telemetry.py`,
  `otel/collector.yaml`.
