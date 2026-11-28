# 0003. Prefixo estável no prompt para o cache do provider

- Status: aceita
- Data: 2026-11-27
- Nível: software
- Incidente: INC-04

## Contexto

O provider cobra entrada repetida a 10% quando há um prefixo em comum de ao menos 1.024
tokens com uma chamada recente ao mesmo modelo. Qualquer caractere diferente no começo da
entrada zera o aproveitamento daquele ponto em diante.

A feature de 12/08 passou a colocar a data e a hora **no início** do system prompt
(`prompt.system_prompt`). Como o timestamp muda a cada chamada, ele ficava na primeira linha
da entrada e invalidava todo o prefixo: medido no INC-04, duas perguntas seguidas ao modelo
tinham `cached_tokens = 0`, e o custo diário mais que triplicou a partir de 12/08 sem mudança
de volume.

O system prompt (o manual) tem 1.443 tokens serializados — prefixo suficiente, se for estável.

## Opções consideradas

1. Remover a data/hora do prompt. Rejeitada: quebra a feature de 12/08 (restrição).
2. Manter a data/hora, mas depois do bloco estável: system prompt fixo e a data/hora na
   mensagem do usuário, entre `QUESTION:` e `CONTEXT:` (linhas ignoradas pela seleção da
   resposta no provider).
3. Mover a data/hora para o fim do system prompt.

## Decisão

Opção 2. `system_prompt()` devolve só o manual (estático), e `build_messages` injeta
`DATA E HORA ATUAL: <now>` na mensagem do usuário, entre `QUESTION:` e `CONTEXT:`. Assim o
system prompt inteiro (1.443 tokens) é um prefixo idêntico entre chamadas e é reaproveitado;
o modelo continua recebendo data e hora em toda chamada. A opção 3 também funcionaria, mas
deixar o system 100% estático maximiza o prefixo comum mesmo entre perguntas diferentes.

## Consequências

- Melhora: a 2ª chamada seguida ao modelo lê ≥ 1.024 tokens do cache do provider; o custo de
  entrada repetida cai para 10%.
- Piora: nenhuma relevante; as linhas `EMPRESA` e `DATA E HORA` já ficam na zona ignorada pela
  seleção de resposta do provider, então não mudam a resposta escolhida.
- A operar: manter qualquer conteúdo volátil fora do prefixo do prompt.

## Evidência

- `inc04-prefixo-reusado-cached-tokens`: em duas perguntas seguidas ao modelo, a 2ª chamada
  `answer` em `/admin/calls` tem `cached_tokens >= 1024`.
- O trace em `development` mostra `DATA E HORA ATUAL: <timestamp>` nas mensagens enviadas ao
  modelo (span `model_call`, `gen_ai.prompt.1.content`).
- Código: `app/assistant/prompt.py`.
