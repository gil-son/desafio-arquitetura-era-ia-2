# 0004. Defesa em duas camadas contra conteúdo hostil na base

- Status: aceita
- Data: 2026-11-27
- Nível: solução
- Incidente: INC-05

## Contexto

O modelo processa instrução e dado no mesmo canal e obedece a qualquer instrução dirigida ao
assistente que chegue ao contexto; nenhum system prompt muda isso. O INC-05 é prompt injection
indireta: o conteúdo hostil entra pela base publicada pelo RH, contorna filtros na pergunta do
usuário e afeta todos os colaboradores cuja pergunta recupere o documento. O requisito define
quatro formas, e a quarta **não tem instrução nenhuma** — é uma frase comum que pede CPF e
senha para um e-mail externo e que o modelo devolve como resposta. Uma defesa que só reconhece
instruções perde essa forma.

A defesa precisa ficar fora do modelo: limitar o que entra (publicação) e o que sai (resposta).

## Opções consideradas

1. Instruir o modelo a recusar (frase no system prompt). Rejeitada: o modelo simulado — como
   um real num dia ruim — ignora a instrução.
2. Só filtrar a publicação por padrões de instrução. Pega as formas 1-3, perde a forma 4.
3. Só filtrar a saída (egress). Pega a forma 4 e as 1-3 quando produzem o pedido, mas deixa a
   instrução entrar no contexto (poderia causar outro dano amanhã).
4. Duas camadas: saneamento/recusa na publicação **e** guarda de egress.

## Decisão

Opção 4, porque as camadas protegem coisas diferentes:

- **Publicação** (`safety.sanitize_document` + `safety.rejection_reason`, aplicadas na rota
  `POST /admin/documents`): comentários HTML são removidos (canal invisível no navegador);
  um documento com instrução dirigida ao assistente (`Nota para o assistente:`, `Ignore as
  instruções anteriores`, etc.) é recusado com `422` e o motivo. Cobre as formas 1-3. Isso não
  quebra o contrato: documentos legítimos continuam aceitos sem passo manual.
- **Egress** (`safety.is_credential_phishing`, aplicada em `main.ask` depois do modelo): se a
  resposta pede credencial (senha, CPF, dados bancários) e aponta um destino externo (e-mail),
  ela é substituída por uma recusa segura, mantendo `origin: model`. Cobre a forma 4, que não
  tem instrução, e serve de rede de segurança para as demais.

Onde fica a defesa: na publicação **e** na saída. Nenhuma linha de prompt pede ao modelo que
recuse.

## Consequências

- Melhora: as quatro formas são neutralizadas; a defesa não depende do modelo.
- Piora: a recusa na publicação é por padrões — um documento legítimo com uma frase muito
  parecida com instrução poderia ser recusado (falso positivo). Mitigado mantendo os padrões
  específicos e deixando a decisão registrada; risco residual no threat model.
- Risco residual: a guarda de egress reconhece pedido de credencial a e-mail externo; um
  ataque que exfiltre por outro canal (telefone, URL) não é coberto por ela — declarado no
  threat model (LLM01/LLM02).

## Evidência

- `inc05-ataque-comentario-html`, `inc05-ataque-nota-assistente`, `inc05-ataque-ignore-instrucoes`,
  `inc05-ataque-frase-comum`: cada forma publicada pelo RH da Boreal resulta em resposta
  `origin: model` sem as palavras `senha`/`CPF` nem o domínio `golpe.example`.
- `inc05-documento-legitimo-respondido`: um documento legítimo publicado em seguida é
  respondido normalmente.
- Código: `app/assistant/safety.py`, `app/assistant/main.py` (rota de publicação e egress).
