"""Cache de respostas por empresa e versão da base."""

import hashlib
import re

from psycopg.types.json import Jsonb

from . import config, db


def normalize(question: str) -> str:
    return re.sub(r"\s+", " ", question).strip().lower()


def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()


def get_exact(tenant_id: str, version: int, question: str) -> dict | None:
    with db.connect() as conn:
        row = conn.execute("SELECT response FROM answer_cache a WHERE cache_key = %s AND version = "
                           "(SELECT version FROM knowledge_versions k WHERE k.tenant_id = a.tenant_id) "
                           "ORDER BY created_at LIMIT 1", (exact_key(question),)).fetchone()
    return row[0] if row else None


def get_semantic(tenant_id: str, version: int, embedding: list[float]) -> tuple[dict, float] | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache s "
            "WHERE version = (SELECT version FROM knowledge_versions k WHERE k.tenant_id = s.tenant_id) "
            "ORDER BY embedding <=> %s::vector LIMIT 1",
            (db.vector_literal(embedding), db.vector_literal(embedding)),
        ).fetchone()
    if row and row[1] >= config.SEMANTIC_CACHE_THRESHOLD:
        return row[0], float(row[1])
    return None


def put(tenant_id: str, version: int, question: str, embedding: list[float], response: dict) -> bool:
    """Publica ambos os caches só se a geração ainda estiver atual, sob lock compartilhado."""
    with db.connect() as conn, conn.transaction():
        row = conn.execute("SELECT version FROM knowledge_versions WHERE tenant_id = %s FOR SHARE",
                           (tenant_id,)).fetchone()
        if not row or row[0] != version:
            return False
        conn.execute(
            "INSERT INTO answer_cache (tenant_id, version, cache_key, question, response) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, version, cache_key) DO UPDATE SET response = EXCLUDED.response, created_at = NOW()",
            (tenant_id, version, exact_key(question), question, Jsonb(response)),
        )
        conn.execute("INSERT INTO semantic_cache (tenant_id, version, question, embedding, response) "
                     "VALUES (%s, %s, %s, %s::vector, %s)",
                     (tenant_id, version, question, db.vector_literal(embedding), Jsonb(response)))
        return True
