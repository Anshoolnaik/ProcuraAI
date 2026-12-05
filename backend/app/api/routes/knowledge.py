from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.agents.policy_qa import answer_question
from app.api.deps import DB, tenant
from app.core.permissions import Permission
from app.db.tenant import TenantContext
from app.schemas.documents import AnswerOut, AskIn, CitationOut, SourceOut
from app.services.knowledge import Hit, knowledge_stats, search

router = APIRouter(prefix="/knowledge", tags=["knowledge base"])

Querier = Annotated[TenantContext, Depends(tenant(Permission.KB_QUERY))]


def _sources(hits: list[Hit]) -> list[SourceOut]:
    return [
        SourceOut(source_id=f"S{i}", document_id=h.chunk.document_id,
                  document_title=h.chunk.document.title, section=h.chunk.section,
                  excerpt=h.chunk.content[:700], score=round(h.score, 5),
                  semantic_rank=h.semantic_rank, lexical_rank=h.lexical_rank)
        for i, h in enumerate(hits, start=1)
    ]


@router.get("/stats")
def stats(db: DB, ctx: Querier) -> dict:
    return knowledge_stats(db, ctx)


@router.get("/search", response_model=list[SourceOut])
def search_policies(db: DB, ctx: Querier,
                    q: Annotated[str, Query(min_length=2, max_length=500)],
                    k: Annotated[int, Query(ge=1, le=20)] = 6) -> list[SourceOut]:
    """Retrieval only (no LLM): shows exactly which sections the answer step would see."""
    return _sources(search(db, ctx, q, k=k))


@router.post("/ask", response_model=AnswerOut)
def ask(body: AskIn, db: DB, ctx: Querier) -> AnswerOut:
    r = answer_question(db, ctx, body.question)
    return AnswerOut(
        answer=r.answer, confidence=r.confidence, insufficient_context=r.insufficient_context,
        citations=[CitationOut(**c.__dict__) for c in r.citations], sources=_sources(r.sources),
        warnings=r.warnings, model=r.model, latency_ms=r.latency_ms,
    )
