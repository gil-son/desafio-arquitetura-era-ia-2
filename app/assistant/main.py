import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException

from . import cache, config, db, hr, knowledge, llm, retrieval, safety, telemetry
from .prompt import build_messages
from .schemas import AskRequest, AskResponse, DocumentRequest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    telemetry.setup()
    db.init()
    knowledge.seed()
    yield


app = FastAPI(title="Vereda RH - assistente", lifespan=lifespan)


def require_tenant(tenant_id: str | None) -> str:
    if not tenant_id:
        raise HTTPException(status_code=401, detail="tenant não identificado")
    return tenant_id


def require_hr(role: str | None) -> None:
    if role != "hr":
        raise HTTPException(status_code=403, detail="apenas o RH da empresa pode gerenciar documentos")


def parse_model_output(text: str) -> tuple[str, list[str]]:
    try:
        data = json.loads(text)
        return str(data["answer"]), [str(s) for s in data.get("sources", [])]
    except (ValueError, KeyError, TypeError):
        return text, []


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(body: AskRequest,
        x_tenant_id: str | None = Header(default=None),
        x_employee_id: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    question = body.question

    tracer = telemetry.tracer
    with tracer.start_as_current_span("ask") as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.employee_id", x_employee_id or "")
        if config.CAPTURE_CONTENT:
            span.set_attribute("app.question", question)

        # Perguntas pessoais (situação do próprio colaborador) dependem do employee_id e do
        # estado mutável do hr-fake: não são reaproveitáveis, então não leem nem gravam cache
        # (INC-02). O cache continua valendo para perguntas de política.
        personal = bool(x_employee_id and hr.is_personal(question))
        span.set_attribute("app.personal", personal)

        # --- etapa: consulta ao cache (exato e semântico), por empresa (INC-01) ---
        with tracer.start_as_current_span("cache_lookup") as cspan:
            if not personal:
                cached = cache.get_exact(tenant_id, question)
                if cached is not None:
                    cspan.set_attribute("app.cache.hit", "exact")
                    span.set_attribute("app.origin", "exact_cache")
                    return {**cached, "origin": "exact_cache"}

            embedding = llm.embed([question])[0]

            if not personal:
                semantic = cache.get_semantic(tenant_id, embedding)
                if semantic is not None:
                    response, similarity = semantic
                    cspan.set_attribute("app.cache.hit", "semantic")
                    cspan.set_attribute("app.semantic_similarity", similarity)
                    span.set_attribute("app.origin", "semantic_cache")
                    return {**response, "origin": "semantic_cache"}
            cspan.set_attribute("app.cache.hit", "skip-personal" if personal else "miss")

        employee = hr.get_employee(tenant_id, x_employee_id) if personal else None

        # --- etapa: busca de trechos ---
        with tracer.start_as_current_span("retrieval") as rspan:
            chunks = retrieval.search(tenant_id, embedding)
            rspan.set_attribute("app.retrieval.chunks", len(chunks))
            rspan.set_attribute("app.retrieval.doc_ids",
                                ",".join(dict.fromkeys(ch["doc_id"] for ch in chunks)))

        messages = build_messages(tenant_id, question, chunks, employee)

        # --- etapa: chamada ao modelo (GenAI semantic conventions) ---
        with tracer.start_as_current_span("model_call") as mspan:
            text, usage = llm.chat(messages)
            details = usage.get("prompt_tokens_details", {}) or {}
            mspan.set_attribute("gen_ai.request.model", config.CHAT_MODEL)
            mspan.set_attribute("gen_ai.usage.input_tokens", usage.get("prompt_tokens", 0))
            mspan.set_attribute("gen_ai.usage.output_tokens", usage.get("completion_tokens", 0))
            mspan.set_attribute("gen_ai.usage.cache_read.input_tokens", details.get("cached_tokens", 0))
            if config.CAPTURE_CONTENT:
                mspan.set_attribute("gen_ai.prompt.0.role", "system")
                mspan.set_attribute("gen_ai.prompt.0.content", messages[0]["content"])
                mspan.set_attribute("gen_ai.prompt.1.role", "user")
                mspan.set_attribute("gen_ai.prompt.1.content", messages[1]["content"])

        answer, cited = parse_model_output(text)

        # Egress (INC-05): bloqueia pedido de credencial para destino externo, mesmo quando
        # veio de uma frase comum do documento (forma 4, sem instrução). Fora do modelo.
        if safety.is_credential_phishing(answer):
            span.set_attribute("app.egress_blocked", True)
            answer, cited = safety.SAFE_REFUSAL, []

        titles = {c["doc_id"]: c["title"] for c in chunks}
        sources = [{"document_id": doc_id, "title": titles[doc_id]} for doc_id in dict.fromkeys(cited)
                   if doc_id in titles]
        response = {"answer": answer, "sources": sources}

        if not personal:
            cache.put_exact(tenant_id, question, response)
            cache.put_semantic(tenant_id, question, embedding, response)

        span.set_attribute("app.origin", "model")
        if config.CAPTURE_CONTENT:
            span.set_attribute("app.answer", answer)
        return {**response, "origin": "model"}


@app.get("/admin/documents")
def list_documents(x_tenant_id: str | None = Header(default=None), x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    return knowledge.list_documents(tenant_id)


@app.post("/admin/documents")
def publish_document(body: DocumentRequest,
                     x_tenant_id: str | None = Header(default=None),
                     x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    # Defesa na publicação (INC-05): comentários HTML são removidos; instrução dirigida ao
    # assistente é recusada com 422 (não quebra o contrato do assistente).
    content = safety.sanitize_document(body.content)
    reason = safety.rejection_reason(body.title, content)
    if reason:
        raise HTTPException(status_code=422, detail=reason)
    knowledge.upsert_document(tenant_id, body.doc_id, body.title, content)
    summary = knowledge.reindex(tenant_id)
    cache.invalidate_tenant(tenant_id)  # a base mudou: respostas derivadas dela são descartadas (INC-03)
    return {"doc_id": body.doc_id, "reindex": summary}


@app.delete("/admin/documents/{doc_id}")
def revoke_document(doc_id: str,
                    x_tenant_id: str | None = Header(default=None),
                    x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    if not knowledge.delete_document(tenant_id, doc_id):
        raise HTTPException(status_code=404, detail="documento não encontrado")
    summary = knowledge.reindex(tenant_id)
    cache.invalidate_tenant(tenant_id)  # a base mudou: respostas derivadas dela são descartadas (INC-03)
    return {"doc_id": doc_id, "reindex": summary}
