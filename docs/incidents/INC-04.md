# INC-04 — Custo com IA triplicou, sem nenhum erro

Relato original: [`incidents/INC-04-custo-sem-erro.md`](../../incidents/INC-04-custo-sem-erro.md)

## Comando de reprodução (ambiente limpo, pela borda)

```bash
curl -s -X POST localhost:8090/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
curl -s "localhost:8090/admin/calls?last=10"   # chamadas 'answer'
```

## O que foi observado (app recebida)

```
answer in= 1643 cached= 0
answer in= 1657 cached= 0
```

As duas chamadas `answer` seguidas têm `cached_tokens = 0`. O provider cobra por match de
prefixo (≥ 1.024 tokens em comum → 10% do preço), mas aqui **nenhum** prefixo é reaproveitado,
embora o system prompt (o manual, grande e idêntico) seja o mesmo nas duas chamadas.

O salto de custo coincide com o CHANGELOG de **2026-08-12**: "o assistente passa a receber a
data e a hora atuais **no início** das instruções do modelo".

## Causa no código

`app/assistant/prompt.py` — a data/hora volátil fica no **começo** do system prompt, que é a
primeira coisa que o provider compara:

```python
def system_prompt() -> str:
    now = datetime.now(BRT).isoformat()
    return f"Data e hora atual: {now}\n\n{MANUAL}"   # 'now' muda a cada chamada → zera o prefixo
```

Como "qualquer caractere diferente no começo da entrada zera o aproveitamento daquele ponto
em diante", o timestamp no início invalida todo o cache de prefixo, e o manual inteiro é
cobrado como entrada nova a cada chamada.

## Correção

Mover a data/hora para **depois** do bloco estável (fim do system e/ou dentro da mensagem do
usuário), deixando o manual grande como prefixo estável ≥ 1.024 tokens. A feature de 12/08
continua: o modelo segue recebendo data e hora em toda chamada (conferível no trace em
`development`).

- ADR: [`docs/adr/0003-estrutura-do-prompt-para-cache-do-provider.md`](../adr/0003-estrutura-do-prompt-para-cache-do-provider.md) — Nível: software
- Item da suíte: `inc04-prefixo-reusado-cached-tokens` (incidente)
