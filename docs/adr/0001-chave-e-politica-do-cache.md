# 0001. Chave e política do cache de respostas

- Status: aceita
- Data: 2026-11-27
- Nível: solução
- Incidentes: INC-01, INC-02

## Contexto

O assistente serve várias empresas e cada colaborador tem uma situação própria. O cache
recebido chaveava a resposta apenas pela pergunta normalizada (`cache.exact_key`) e o cache
semântico era global, sem filtro por empresa (`cache.get_semantic`). Consequências medidas:

- INC-01: a resposta da Padaria Estrela ("vale-refeição R$ 35,00") foi servida à Metalúrgica
  Boreal (`origin=semantic_cache`), empresa que nem tem esse documento.
- INC-02: o saldo de férias da Ana (18 dias) foi servido ao Carlos (`origin=exact_cache`), e
  uma alteração no `hr-fake` não aparecia porque a resposta antiga ficava no cache.

Cache em IA amplifica: uma entrada errada é servida a todo mundo que pergunte algo parecido.
A chave precisa conter tudo de que a resposta depende; e nem toda resposta é reaproveitável.

## Opções consideradas

1. Desligar o cache. Resolve INC-01 e INC-02, mas devolve o custo (INC-04) — rejeitada pela
   restrição do desafio.
2. Chavear por empresa e nunca cachear respostas pessoais.
3. Chavear por empresa e por colaborador, cacheando também as pessoais com TTL curto.

## Decisão

Opção 2. A empresa (`tenant_id`) entra na chave do cache exato e no filtro do cache semântico:
uma resposta gerada para uma empresa nunca é candidata para outra. Respostas a perguntas
pessoais (as que consultam o `hr-fake`, detectadas antes da consulta ao cache) não leem nem
gravam o cache — dependem do `employee_id` e do estado mutável do `hr-fake`, logo não são
reaproveitáveis. O cache continua valendo para perguntas de política, inclusive entre
colaboradores da mesma empresa.

A opção 3 foi recusada: cachear pessoal com TTL ainda serviria dado desatualizado dentro da
janela e exigiria calibrar o TTL — complexidade sem ganho, já que o custo das perguntas
pessoais é pequeno frente ao risco.

## Consequências

- Melhora: isolamento entre empresas garantido na camada de cache; saldo/benefícios sempre
  refletem o `hr-fake` atual.
- Piora: perguntas pessoais sempre chamam o modelo (custo maior nelas), aceitável porque são
  minoria e o prefixo do prompt é reaproveitado (ADR 0003).
- A operar: o schema do cache ganhou a coluna `tenant_id`; mudança de schema exige subir com
  volume limpo (`docker compose down -v`), o que o avaliador já faz.

## Evidência

- `inc01-vr-boreal-depois-da-estrela`: Boreal não recebe "R$ 35,00" nem o documento da Estrela.
- `inc01-cache-mesma-empresa-reusa`: outro colaborador da Estrela vem do cache, sem nova
  chamada `answer` em `/admin/calls`.
- `inc02-saldo-carlos-nao-vem-de-ana` e `inc02-saldo-atualiza-apos-patch`: cada um vê o
  próprio saldo, e um `PATCH` no `hr-fake` aparece na pergunta seguinte.
- Código: `app/assistant/cache.py` (chave/filtro por `tenant_id`), `app/assistant/main.py`
  (`personal` pula o cache).
