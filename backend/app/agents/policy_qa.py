"""Policy question answering (RAG) with verified citations.

1. Hybrid search returns this organization's most relevant policy sections (S1..Sn).
2. The LLM answers only from those sections (fenced as data) and must cite source ids with a
   verbatim quote.
3. Every citation is checked in code: the source id must be one we supplied, and the quote must
   actually occur in that section (whitespace/case-insensitive). Unverifiable citations are
   dropped and the answer is flagged, so a fabricated citation can never be shown as real.
"""
import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.ai.client import AICallContext, get_ai_client
from app.ai.safety import fence_untrusted
from app.db.tenant import TenantContext
from app.services.knowledge import Hit, search

OPERATION = "policy_answer"


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str = Field(pattern=r"^S\d{1,2}$", description="Id of the source, e.g. 'S2'.")
    quote: str = Field(min_length=3, max_length=600,
                       description="Exact words copied from that source that support the answer.")


class PolicyAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str = Field(min_length=1, max_length=2500)
    citations: list[Citation] = Field(default_factory=list, max_length=8)
    insufficient_context: bool = Field(
        description="True if the sources do not contain the answer.")
    confidence: Literal["high", "medium", "low"]


SYSTEM_PROMPT = """You answer questions about the company's procurement policies.

Use ONLY the numbered policy sources provided. For every statement, cite the source id and copy
the exact supporting words from that source into `quote` (verbatim, no paraphrasing).
If the sources do not answer the question, say so, set insufficient_context to true and give no
citations. Never use outside knowledge, never invent policy numbers, thresholds or documents.
Keep answers short and specific: state thresholds, numbers and conditions exactly.

{rules}"""


_SPACE = re.compile(r"\s+")


def _normalise(s: str) -> str:
    s = s.replace("**", "").replace("|", " ").replace("`", "")
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return _SPACE.sub(" ", s).strip().lower().rstrip(".")


@dataclass
class VerifiedCitation:
    source_id: str
    document_id: str
    document_title: str
    section: str | None
    quote: str
    verified: bool


@dataclass
class QAResult:
    answer: str
    confidence: str
    insufficient_context: bool
    citations: list[VerifiedCitation]
    sources: list[Hit]
    warnings: list[str] = field(default_factory=list)
    model: str | None = None
    latency_ms: int | None = None


def build_sources(hits: list[Hit]) -> str:
    blocks = []
    for i, h in enumerate(hits, start=1):
        doc = h.chunk.document
        blocks.append(f"[S{i}] {doc.title} — {h.chunk.section or ''}\n{h.chunk.content}")
    return "\n\n".join(blocks)


def verify_citations(raw: list[Citation], hits: list[Hit]) -> tuple[list[VerifiedCitation], list[str]]:
    by_id = {f"S{i}": h for i, h in enumerate(hits, start=1)}
    verified: list[VerifiedCitation] = []
    warnings: list[str] = []
    for c in raw:
        hit = by_id.get(c.source_id)
        if hit is None:
            warnings.append(f"A citation to unknown source {c.source_id} was removed.")
            continue
        ok = _normalise(c.quote) in _normalise(f"{hit.chunk.section or ''} {hit.chunk.content}")
        verified.append(VerifiedCitation(
            source_id=c.source_id, document_id=str(hit.chunk.document_id),
            document_title=hit.chunk.document.title, section=hit.chunk.section,
            quote=c.quote, verified=ok,
        ))
        if not ok:
            warnings.append(f"The quote attributed to {c.source_id} could not be found word for "
                            "word in that source; check it before relying on it.")
    return verified, warnings


def answer_question(db: Session, ctx: TenantContext, question: str, *, k: int = 6) -> QAResult:
    hits = search(db, ctx, question, k=k, operation="policy_search")
    if not hits:
        return QAResult(answer="No policy documents are available to answer this question.",
                        confidence="low", insufficient_context=True, citations=[], sources=[],
                        warnings=["The knowledge base is empty for your organization."])
    fenced = fence_untrusted(build_sources(hits), "policies")
    result = get_ai_client().generate_structured(
        AICallContext(org_id=ctx.org_id, user_id=ctx.user_id, operation=OPERATION),
        schema=PolicyAnswer,
        system=SYSTEM_PROMPT.format(rules=fenced.rules),
        prompt=f"Policy sources:\n{fenced.text}\n\nQuestion: {question}",
    )
    out = result.data
    citations, warnings = verify_citations(out.citations, hits)
    if not out.insufficient_context and not any(c.verified for c in citations):
        warnings.append("This answer has no verified citation. Treat it as unconfirmed.")
    return QAResult(
        answer=out.answer, confidence=out.confidence if any(c.verified for c in citations)
        or out.insufficient_context else "low",
        insufficient_context=out.insufficient_context, citations=citations, sources=hits,
        warnings=warnings, model=result.model, latency_ms=result.latency_ms,
    )
