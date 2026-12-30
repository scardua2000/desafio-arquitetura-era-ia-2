import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException

from . import cache, db, hr, knowledge, llm, policy, retrieval, telemetry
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

    with telemetry.tracer.start_as_current_span("ask") as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.employee_id", x_employee_id or "")
        if telemetry.capture_content():
            span.set_attribute("app.question", question)

        # A decisão precede qualquer consulta ao cache, inclusive o semântico.
        personal = hr.is_personal(question)
        employee = hr.get_employee(tenant_id, x_employee_id) if personal and x_employee_id else None
        cacheable = not personal and employee is None
        for _ in range(3):
            version = knowledge.current_version(tenant_id)
            with telemetry.tracer.start_as_current_span("cache.exact") as cache_span:
                cache_span.set_attribute("app.cache.bypassed", not cacheable)
                cached = cache.get_exact(tenant_id, version, question) if cacheable else None
            if cacheable:
                if cached is not None and policy.safe_response(cached):
                    if knowledge.current_version(tenant_id) != version:
                        continue
                    span.set_attribute("app.origin", "exact_cache")
                    return {**cached, "origin": "exact_cache"}

            embedding = llm.embed([question])[0]
            if cacheable:
                with telemetry.tracer.start_as_current_span("cache.semantic"):
                    semantic = cache.get_semantic(tenant_id, version, embedding)
                if semantic is not None:
                    response, similarity = semantic
                    if policy.safe_response(response):
                        if knowledge.current_version(tenant_id) != version:
                            continue
                        span.set_attribute("app.origin", "semantic_cache")
                        span.set_attribute("app.semantic_similarity", similarity)
                        return {**response, "origin": "semantic_cache"}

            with telemetry.tracer.start_as_current_span("retrieval.search"):
                chunks = [c for c in retrieval.search(tenant_id, embedding)
                          if not policy.violation(c["title"] + "\n" + c["content"])]
            messages = build_messages(tenant_id, question, chunks, employee)
            with telemetry.tracer.start_as_current_span("gen_ai.chat") as model_span:
                model_span.set_attribute("gen_ai.request.model", llm.config.CHAT_MODEL)
                if telemetry.capture_content():
                    model_span.set_attribute("gen_ai.request.messages", json.dumps(messages, ensure_ascii=False))
                text, usage = llm.chat(messages)
                model_span.set_attribute("gen_ai.usage.input_tokens", usage.get("prompt_tokens", 0))
                model_span.set_attribute("gen_ai.usage.output_tokens", usage.get("completion_tokens", 0))
                model_span.set_attribute("gen_ai.usage.cache_read.input_tokens", usage.get("prompt_tokens_details", {}).get("cached_tokens", 0))
            answer, cited = parse_model_output(text)
            titles = {c["doc_id"]: c["title"] for c in chunks}
            sources = [{"document_id": doc_id, "title": titles[doc_id]} for doc_id in dict.fromkeys(cited)
                       if doc_id in titles]
            response = {"answer": answer, "sources": sources}
            if not policy.safe_response(response):
                answer = policy.GENERIC
                response = {"answer": answer, "sources": []}
                cacheable = False

            if cacheable and not cache.put(tenant_id, version, question, embedding, response):
                continue
            if knowledge.current_version(tenant_id) != version:
                continue
            span.set_attribute("app.origin", "model")
            if telemetry.capture_content():
                span.set_attribute("app.answer", answer)
            span.set_attribute("app.total_tokens", usage.get("total_tokens", 0))
            return {**response, "origin": "model"}
        raise HTTPException(status_code=503, detail="base alterada durante a consulta; tente novamente")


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
    reason = policy.violation(body.title + "\n" + body.content)
    if reason:
        raise HTTPException(status_code=422, detail=f"Documento recusado pela política: {reason}")
    summary = knowledge.change_document(tenant_id, body.doc_id, body.title, body.content)
    return {"doc_id": body.doc_id, "reindex": summary}


@app.delete("/admin/documents/{doc_id}")
def revoke_document(doc_id: str,
                    x_tenant_id: str | None = Header(default=None),
                    x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    summary = knowledge.change_document(tenant_id, doc_id)
    if summary is None:
        raise HTTPException(status_code=404, detail="documento não encontrado")
    return {"doc_id": doc_id, "reindex": summary}
