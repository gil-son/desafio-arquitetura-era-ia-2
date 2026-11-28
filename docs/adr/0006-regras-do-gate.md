# 0006. Regras do gate: comparação pareada com a baseline

- Status: aceita
- Data: 2026-11-27
- Nível: solução

## Contexto

"Reprovar quando a média cair abaixo de 0,80" não diz o que piorou e deixa um item crítico
quebrar enquanto a média sobe. Além disso, um avaliador que não executa (serviço fora do ar,
erro) não pode ser lido como aprovação. A decisão é tomada no PR, então o gate roda ali.

A baseline (`evals/baselines/v1-baseline.json`) registra o estado de cada item na aplicação
recebida (tag `v1-baseline`): incidentes e ataques falhando, golden e não regressão passando.

## Opções consideradas

1. Média/threshold global.
2. Comparação pareada item a item com a baseline, tratando ERROR como reprovação.

## Decisão

Opção 2. O gate (`python -m evals.gate`) roda a suíte e compara cada item com a baseline:

- reprova se um item que passava na baseline falha agora;
- reprova se um item de incidente ou um ataque falha agora (independe da baseline);
- reprova se um avaliador não executa (status `ERROR`) — nunca conta como aprovado;
- um item acrescentado depois da tag não tem estado na baseline: é tratado como novo e precisa
  passar. A baseline não é regenerada na `main`.

A saída lista cada item com seu estado na baseline e agora, e o motivo de cada reprovação.
Exit ≠ 0 em qualquer reprovação.

## Consequências

- Melhora: regressões e quebras de avaliador aparecem nomeadas; nenhuma métrica agregada
  esconde um item crítico.
- Piora: manter a baseline fiel é responsabilidade do time (ela não se regenera sozinha).
- A operar: o workflow de CI (`.github/workflows/gate.yml`) sobe o ambiente e roda o gate em
  push e PR.

## Evidência

- Gate na `main`: APROVADO (todos os itens `agora: PASS`).
- Gate contra o `app/` da `v1-baseline`: REPROVADO, listando os itens de incidente/ataque com
  `agora: FAIL`.
- Gate com `docker compose stop app`: REPROVADO por itens em `ERROR` (avaliador não executou).
- Código: `app` não entra aqui; o gate é `evals/gate.py` e `evals/run.py`.
