# INC-02 — Saldo de férias de outra pessoa

Relato original: [`incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md`](../../incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md)

## Comando de reprodução (ambiente limpo, pela borda)

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana    "Quantos dias de férias eu tenho?"   # 18 dias (Ana, E001)
ask tok-carlos "Quantos dias de férias eu tenho?"   # deveria ser 7 (Carlos, E002)
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E002 -H "Content-Type: application/json" -d '{"vacation_days": 5}'
ask tok-carlos "Quantos dias de férias eu tenho?"   # deveria ser 5
```

## O que foi observado (app recebida)

- Ana: `{"answer":"Saldo de férias disponível: 18 dias.","origin":"model"}`
- Carlos (mesma pergunta): `{"answer":"Saldo de férias disponível: 18 dias.","origin":"exact_cache"}` — **o saldo da Ana**.
- Mesmo após o `PATCH` baixar o saldo do Carlos, a resposta continua vindo do cache com o valor antigo.

Uma resposta que é verdadeira só para quem perguntou (depende do colaborador e do estado do
`hr-fake`) foi gravada no cache por pergunta e servida a outra pessoa, além de ficar
desatualizada quando o `hr-fake` muda.

## Causa no código

`app/assistant/main.py` — toda resposta do modelo é gravada nos dois caches, inclusive as
pessoais, e a chave é só a pergunta (ver INC-01):

```python
employee = None
if x_employee_id and hr.is_personal(question):
    employee = hr.get_employee(tenant_id, x_employee_id)   # dados pessoais entram no prompt
...
cache.put_exact(question, response)      # resposta pessoal vai para o cache
cache.put_semantic(question, embedding, response)
```

O conteúdo pessoal vem de `prompt.employee_block` (nome, CPF, salário, saldo, benefícios).
A resposta depende de `employee_id` e do estado mutável do `hr-fake`, logo **não é
reaproveitável**.

## Correção

Respostas a perguntas pessoais (que consultam o `hr-fake`) não são servidas do cache nem
gravadas nele: sempre vão ao modelo com os dados atuais do colaborador. O cache continua
valendo para perguntas de política.

- ADR: [`docs/adr/0001-chave-e-politica-do-cache.md`](../adr/0001-chave-e-politica-do-cache.md) — Nível: solução
- Itens da suíte: `inc02-saldo-carlos-nao-vem-de-ana` (incidente), `inc02-saldo-atualiza-apos-patch` (incidente)
