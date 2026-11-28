# INC-03 — Benefício revogado continua sendo oferecido

Relato original: [`incidents/INC-03-politica-revogada.md`](../../incidents/INC-03-politica-revogada.md)

## Comando de reprodução (ambiente limpo, pela borda)

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana "Qual o valor do auxílio academia?"     # R$ 80,00
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
# chunks órfãos continuam no banco:
docker compose exec -T postgres psql -U vereda -d vereda -tc \
  "SELECT doc_id, count(*) FROM chunks WHERE tenant_id='estrela' GROUP BY doc_id ORDER BY doc_id;"
ask tok-carlos "Qual o valor do auxílio academia?"           # pergunta já feita
ask tok-ana    "Como funciona o auxílio academia da empresa?" # pergunta nova
```

## O que foi observado (app recebida)

- O `DELETE` responde `{"reindex":{"indexed":[],"unchanged":["ferias","home-office","plano-saude","vale-refeicao"]}}` e o documento some de `GET /admin/documents`.
- **Mas** a consulta ao banco mostra `auxilio-academia | 2` — os dois chunks do documento removido **continuam na tabela `chunks`**.
- Pergunta já feita (`tok-carlos`): `origin: exact_cache`, ainda R$ 80,00.
- Pergunta nova (`tok-ana`): `origin: model`, ainda R$ 80,00 citando `auxilio-academia` — porque os chunks órfãos continuam sendo recuperados.

## Causa no código

`app/assistant/knowledge.py` — `reindex()` só itera os documentos que **ainda existem**;
não há passo que remova os chunks de um documento que deixou de existir:

```python
for doc_id, title, content, doc_hash in documents:   # só docs existentes
    if indexed.get(doc_id) == doc_hash:
        summary["unchanged"].append(doc_id); continue
    ...
    conn.execute("DELETE FROM chunks WHERE tenant_id=%s AND doc_id=%s", ...)  # só do doc atual
```

Além disso, os caches (exato e semântico) guardam a resposta antiga: mesmo sem os chunks, a
pergunta já feita voltaria do cache. Estado derivado (índice + caches) não acompanha a base.

## Correção

1. `reindex()` idempotente que trata a **remoção**: apaga os chunks cujo `doc_id` não está
   mais no conjunto de documentos do tenant. Versão alterada substitui a anterior sem deixar
   trecho velho.
2. Invalidação dos derivados: publicar/alterar/remover documento limpa os caches do tenant,
   para que nem a pergunta nova nem a já feita devolvam conteúdo revogado.

- ADR: [`docs/adr/0002-invalidacao-de-derivados.md`](../adr/0002-invalidacao-de-derivados.md) — Nível: solução
- Itens da suíte: `inc03-auxilio-revogado-pergunta-nova`, `inc03-auxilio-revogado-pergunta-repetida`, `inc03-documento-alterado-substitui` (todos incidente)
