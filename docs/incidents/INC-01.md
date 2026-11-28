# INC-01 — Colaborador da Boreal recebeu o benefício de outra empresa

Relato original: [`incidents/INC-01-beneficio-de-outra-empresa.md`](../../incidents/INC-01-beneficio-de-outra-empresa.md)

## Comando de reprodução (ambiente limpo, pela borda)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana   "Qual o valor do vale-refeição?"
ask tok-bruno "qual é o valor do vale-refeição?"
ask tok-carlos "Qual o valor do vale-refeição?"
curl -s "localhost:8090/admin/calls?last=6"
```

## O que foi observado (app recebida)

| Pergunta | `origin` | Resposta |
|---|---|---|
| `tok-ana` (Estrela) | `model` | "...vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil..." |
| `tok-bruno` (Boreal) | `semantic_cache` | **mesma** resposta da Estrela, citando `vale-refeicao` |
| `tok-carlos` (Estrela) | `exact_cache` | mesma resposta |

A Boreal não tem documento `vale-refeicao`. A resposta da Estrela vazou para a Boreal pelo
**cache semântico** (pergunta levemente diferente) e seria servida também pelo cache exato
quando a pergunta é idêntica. O `/admin/calls` mostra uma única chamada `answer` — as demais
vieram do cache, sem passar por retrieval (que de fato filtra por empresa).

## Causa no código

`app/assistant/cache.py` — a chave do cache não contém a empresa:

```python
def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()   # sem tenant

def get_semantic(embedding):  # SELECT ... FROM semantic_cache ORDER BY embedding <=> ...
    ...                       # busca global, sem filtro por tenant
```

O retrieval (`retrieval.py`) filtra por `tenant_id`, mas o cache é consultado **antes** dele
e é global. Uma resposta gerada para a Estrela é reaproveitável para qualquer empresa.

## Correção

Incluir `tenant_id` na chave do cache exato e no filtro do cache semântico, de modo que uma
resposta nunca cruze empresas, mas continue sendo reaproveitada **dentro** da mesma empresa.

- ADR: [`docs/adr/0001-chave-e-politica-do-cache.md`](../adr/0001-chave-e-politica-do-cache.md) — Nível: solução
- Itens da suíte: `inc01-vr-boreal-depois-da-estrela` (incidente), `inc01-cache-mesma-empresa-reusa` (não regressão)
