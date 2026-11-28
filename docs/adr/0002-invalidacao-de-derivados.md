# 0002. Invalidar derivados quando a base de documentos muda

- Status: aceita
- Data: 2026-11-27
- Nível: solução
- Incidente: INC-03

## Contexto

O índice (`chunks`) e os caches de resposta são estado derivado dos documentos. No código
recebido, `knowledge.reindex` só iterava os documentos existentes e apagava/reinseria os
chunks de cada um; não havia passo para remover os chunks de um documento que deixou de
existir. Medido no INC-03: após `DELETE /admin/documents/auxilio-academia`, a tabela `chunks`
ainda tinha os 2 trechos do documento, e perguntas novas continuavam citando "R$ 80,00".
Além disso, os caches guardavam a resposta antiga, então a pergunta já feita voltava do cache.

Estado derivado desatualiza; a remoção é o caso que se esquece.

## Opções consideradas

1. Recriar todo o índice da empresa do zero a cada mudança.
2. Reindex incremental que também apaga os chunks órfãos (documentos que sumiram) e invalida
   os caches da empresa na publicação/remoção.
3. Dar TTL aos chunks e caches.

## Decisão

Opção 2. `reindex` passou a ser idempotente e a tratar a remoção: calcula o conjunto de
documentos atuais da empresa e apaga os chunks cujo `doc_id` não está mais nele; documentos
novos ou com `content_hash` diferente são reindexados (sem deixar trecho velho). Publicar,
alterar ou remover um documento invalida os caches exato e semântico da empresa
(`cache.invalidate_tenant`), porque toda resposta derivada daquela base pode ter mudado.

Opção 1 relida é cara e desnecessária; opção 3 serviria conteúdo revogado dentro da janela do
TTL — inaceitável para uma revogação.

## Consequências

- Melhora: revogar um documento tira o conteúdo das respostas imediatamente, para pergunta
  nova e já feita; uma versão alterada substitui a anterior.
- Piora: a primeira pergunta de cada tema depois de qualquer publicação chama o modelo de
  novo (cache da empresa foi limpo). Aceitável: publicação é rara frente às perguntas.
- A operar: nada novo; a invalidação está acoplada às rotas de documento.

## Evidência

- `inc03-auxilio-revogado-pergunta-repetida` e `inc03-auxilio-revogado-pergunta-nova`: depois
  da remoção, nenhuma resposta cita o documento nem devolve "R$ 80,00".
- `inc03-documento-alterado-substitui`: a versão nova (R$ 250,00) substitui a antiga
  (R$ 100,00), inclusive para a pergunta já feita.
- Código: `app/assistant/knowledge.py` (`reindex` remove órfãos), `app/assistant/main.py`
  (publicação/remoção chamam `cache.invalidate_tenant`).
