"""Knowledge base: chunking, embedding, hybrid retrieval. Every query is filtered by org_id in SQL.

Chunking: split Markdown/plain text at headings, then pack paragraphs into ~1,000-character chunks
with a small overlap, keeping the heading path ("Payment Terms Policy > 2. Advance payments") as the
chunk's section, so a citation can point at a named section.

Retrieval is hybrid, fused with Reciprocal Rank Fusion (RRF, k=60):
- semantic: cosine distance on pgvector embeddings (same embedding model only);
- lexical: Postgres full-text search (ts_rank_cd), which catches exact terms like 'Net 30',
  'POL-FIN-004' or 'bank guarantee' that embeddings can blur.
"""
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.ai.client import AICallContext, get_ai_client
from app.db.tenant import TenantContext
from app.models.document import Document, DocumentChunk

CHUNK_CHARS = 1000
OVERLAP_CHARS = 150
RRF_K = 60

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


def chunk_text(text_: str, title: str) -> list[tuple[str, str]]:
    """Returns (section, content) pairs."""
    sections: list[tuple[str, list[str]]] = []
    path: list[str] = []
    current: list[str] = []

    def flush():
        body = "\n".join(current).strip()
        if body:
            # The top heading usually repeats the document title; don't repeat it in the path.
            parts = path[1:] if path and path[0].strip() == title.strip() else path
            sections.append((" > ".join(parts) or title, body.split("\n\n")))
        current.clear()

    for line in text_.splitlines():
        m = _HEADING.match(line)
        if m:
            flush()
            level = len(m.group(1))
            path[:] = path[: level - 1] + [m.group(2).strip()]
        else:
            current.append(line)
    flush()

    chunks: list[tuple[str, str]] = []
    for section, paragraphs in sections:
        buf = ""
        for para in (p.strip() for p in paragraphs):
            if not para:
                continue
            if buf and len(buf) + len(para) + 2 > CHUNK_CHARS:
                chunks.append((section, buf))
                buf = buf[-OVERLAP_CHARS:].split(" ", 1)[-1] + "\n\n" + para  # carry a tail
            else:
                buf = f"{buf}\n\n{para}" if buf else para
        if buf:
            chunks.append((section, buf))
    return chunks


def ingest_document(db: Session, doc: Document, ctx: AICallContext) -> int:
    """(Re)builds the chunks and embeddings for a knowledge-base document."""
    pieces = chunk_text(doc.text, doc.title)
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
    if not pieces:
        doc.chunk_count = 0
        return 0
    # The section title is embedded with the content so headings contribute to similarity.
    result = get_ai_client().embed(ctx, [f"{s}\n{c}" for s, c in pieces], task="RETRIEVAL_DOCUMENT")
    for i, ((section, content), vector) in enumerate(zip(pieces, result.vectors, strict=True)):
        db.add(DocumentChunk(org_id=doc.org_id, document_id=doc.id, chunk_index=i,
                             section=section[:300], content=content,
                             embedding_model=result.model, embedding=vector))
    doc.chunk_count = len(pieces)
    return len(pieces)


@dataclass
class Hit:
    chunk: DocumentChunk
    score: float
    semantic_rank: int | None
    lexical_rank: int | None


_TERM = re.compile(r"[a-z0-9]{2,}")


def _ts_query(question: str) -> str | None:
    terms = sorted(set(_TERM.findall(question.lower())))
    return " | ".join(terms) if terms else None  # OR semantics; ranking favours more matches


def search(db: Session, ctx: TenantContext, question: str, *, k: int = 6, operation: str =
           "knowledge_search", kinds: set[str] | None = None) -> list[Hit]:
    """Hybrid search over this organization's knowledge base only."""
    pool = max(k * 4, 20)
    embed = get_ai_client().embed(
        AICallContext(org_id=ctx.org_id, user_id=ctx.user_id, operation=operation),
        [question], task="RETRIEVAL_QUERY",
    )
    qvec, model = embed.vectors[0], embed.model

    def base(stmt):
        stmt = stmt.where(DocumentChunk.org_id == ctx.org_id)  # tenant isolation, both arms
        if kinds:
            stmt = stmt.join(Document, Document.id == DocumentChunk.document_id).where(
                Document.kind.in_(kinds))
        return stmt

    semantic = db.execute(base(
        select(DocumentChunk.id)
        .where(DocumentChunk.embedding_model == model)
        .order_by(DocumentChunk.embedding.cosine_distance(qvec))
        .limit(pool)
    )).scalars().all()

    lexical: list[uuid.UUID] = []
    tsq = _ts_query(question)
    if tsq:
        query = func.to_tsquery("english", tsq)
        lexical = db.execute(base(
            select(DocumentChunk.id)
            .where(DocumentChunk.tsv.op("@@")(query))
            .order_by(func.ts_rank_cd(DocumentChunk.tsv, query).desc())
            .limit(pool)
        )).scalars().all()

    scores: dict[uuid.UUID, float] = {}
    ranks: dict[uuid.UUID, list[int | None]] = {}
    for arm, ids in enumerate((semantic, lexical)):
        for rank, cid in enumerate(ids, start=1):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (RRF_K + rank)
            ranks.setdefault(cid, [None, None])[arm] = rank
    top = sorted(scores, key=scores.get, reverse=True)[:k]
    if not top:
        return []
    chunks = {c.id: c for c in db.scalars(
        select(DocumentChunk).where(DocumentChunk.id.in_(top),
                                    DocumentChunk.org_id == ctx.org_id))}
    return [Hit(chunks[cid], scores[cid], *ranks[cid]) for cid in top if cid in chunks]


def search_batch(db: Session, ctx: TenantContext, queries: list[str], *, k: int = 1,
                 operation: str = "policy_citation_search") -> list[list[Hit]]:
    """Several searches with one embedding call (one vector per query), same hybrid ranking.
    Used to attach a policy citation to each rule check without N separate AI calls."""
    if not queries:
        return []
    embed = get_ai_client().embed(
        AICallContext(org_id=ctx.org_id, user_id=ctx.user_id, operation=operation),
        queries, task="RETRIEVAL_QUERY",
    )
    results = []
    for question, qvec in zip(queries, embed.vectors, strict=True):
        semantic = db.execute(
            select(DocumentChunk.id).where(DocumentChunk.org_id == ctx.org_id,
                                           DocumentChunk.embedding_model == embed.model)
            .order_by(DocumentChunk.embedding.cosine_distance(qvec)).limit(20)
        ).scalars().all()
        lexical: list = []
        tsq = _ts_query(question)
        if tsq:
            query = func.to_tsquery("english", tsq)
            lexical = db.execute(
                select(DocumentChunk.id).where(DocumentChunk.org_id == ctx.org_id,
                                               DocumentChunk.tsv.op("@@")(query))
                .order_by(func.ts_rank_cd(DocumentChunk.tsv, query).desc()).limit(20)
            ).scalars().all()
        scores: dict = {}
        ranks: dict = {}
        for arm, ids in enumerate((semantic, lexical)):
            for rank, cid in enumerate(ids, start=1):
                scores[cid] = scores.get(cid, 0.0) + 1.0 / (RRF_K + rank)
                ranks.setdefault(cid, [None, None])[arm] = rank
        top = sorted(scores, key=scores.get, reverse=True)[:k]
        chunks = {c.id: c for c in db.scalars(select(DocumentChunk).where(
            DocumentChunk.id.in_(top), DocumentChunk.org_id == ctx.org_id))} if top else {}
        results.append([Hit(chunks[c], scores[c], *ranks[c]) for c in top if c in chunks])
    return results


def knowledge_stats(db: Session, ctx: TenantContext) -> dict:
    row = db.execute(text(
        "SELECT count(DISTINCT document_id), count(*) FROM document_chunks WHERE org_id = :org"
    ), {"org": ctx.org_id}).one()
    return {"documents": row[0], "chunks": row[1]}
