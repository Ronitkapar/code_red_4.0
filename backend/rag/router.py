"""POST /api/rag/query — approved hospital policy lookup (agent tool `retrieve_hospital_policy`).

Local KB search, so it is NOT blocked by the hms_timeout fault.
"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from rag.retriever import retrieve_hospital_policy
from safety.pii_masker import write_audit_log

router = APIRouter(prefix="/api/rag", tags=["rag"])


class RagQueryIn(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=3, ge=1, le=5)
    session_id: str | None = None


@router.post("/query")
async def rag_query(body: RagQueryIn):
    result = await retrieve_hospital_policy(body.query, top_k=body.top_k)
    await write_audit_log(
        body.session_id,
        "RAG_QUERY",
        "rag_retriever",
        {
            "query": body.query,
            "status": result["status"],
            "doc_ids": [c["doc_id"] for c in result["chunks"]],
            "top_score": result["top_score"],
        },
        result["latency_ms"],
    )
    return result
