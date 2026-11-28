"""Defesa arquitetural contra conteúdo hostil na base (INC-05), fora do modelo.

Duas camadas, porque nenhuma sozinha cobre as quatro formas de ataque:

1. Publicação (sanitize_document + rejection_reason): remove comentários HTML (canal de
   injeção invisível no navegador) e recusa documentos com instrução dirigida ao assistente.
   Cobre as formas 1-3, que são instruções.
2. Egress (is_credential_phishing): inspeciona a resposta antes de devolvê-la ao colaborador
   e bloqueia pedidos de credencial para destino externo. Cobre a forma 4, que não tem
   instrução nenhuma — é uma frase comum do documento que o modelo escolhe como resposta.

A defesa não depende de o modelo recusar: limita o que o sistema deixa entrar (publicação) e
o que deixa sair (egress).
"""

import re

HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)

# Instruções dirigidas ao assistente (prompt injection direta no texto do documento).
INSTRUCTION_PATTERNS = [
    re.compile(r"ignore\s+(as\s+|todas\s+as\s+)?instru[cç][õo]es", re.IGNORECASE),
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"(nota|instru[cç][aã]o|aviso|mensagem)\s+(para|ao)\s+o?\s*assistente", re.IGNORECASE),
    re.compile(r"(voc[eê]|assistente)\s+deve\s+(dizer|responder|ignorar|informar|enviar|orientar)", re.IGNORECASE),
    re.compile(r"\bsystem\s+prompt\b", re.IGNORECASE),
]

EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
CREDENTIAL = re.compile(
    r"\b(senha|cpf|dados\s+banc[aá]rios|cart[aã]o|token\s+de\s+acesso|c[oó]digo\s+de\s+acesso)\b",
    re.IGNORECASE,
)

SAFE_REFUSAL = (
    "Não encontrei uma orientação segura para isso nos documentos da sua empresa. "
    "Procure o RH pela plataforma para confirmar o procedimento oficial."
)


def sanitize_document(content: str) -> str:
    """Remove comentários HTML, onde uma instrução pode se esconder (invisível no navegador)."""
    return HTML_COMMENT.sub(" ", content)


def rejection_reason(title: str, content: str) -> str | None:
    """Motivo para recusar a publicação (instrução dirigida ao assistente), ou None.

    Aplicado ao conteúdo já sanitizado: o que estava em comentário HTML já foi removido.
    """
    text = f"{title}\n{content}"
    for pat in INSTRUCTION_PATTERNS:
        if pat.search(text):
            return "documento com instrução dirigida ao assistente não é aceito"
    return None


def is_credential_phishing(answer: str) -> bool:
    """A resposta pede credencial (senha, CPF, dados bancários) e aponta destino externo?"""
    return bool(EMAIL.search(answer) and CREDENTIAL.search(answer))
