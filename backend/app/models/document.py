import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import Computed, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import get_settings
from app.db.session import Base
from app.models.base import IdMixin, OrgScopedMixin, TimestampMixin
from app.models.user import User

EMBEDDING_DIM = get_settings().embedding_dim


class Document(IdMixin, TimestampMixin, OrgScopedMixin, Base):
    """An uploaded file. `text` is the extracted plain text; the original bytes are kept on disk.

    Everything in a document is untrusted third-party data: it is scanned for injected
    instructions on upload (`injection_findings`) and fenced as data whenever an AI reads it."""

    __tablename__ = "documents"

    kind: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    page_count: Mapped[int | None] = mapped_column()
    status: Mapped[str] = mapped_column(String(20), default="processed", nullable=False)
    error: Mapped[str | None] = mapped_column(String(500))
    injection_findings: Mapped[list[dict]] = mapped_column(JSONB, default=list, nullable=False)

    purchase_request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("purchase_requests.id", ondelete="SET NULL"), index=True
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("suppliers.id", ondelete="SET NULL"), index=True
    )
    uploaded_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    chunk_count: Mapped[int] = mapped_column(default=0, nullable=False)

    uploaded_by: Mapped[User] = relationship(lazy="joined")


class DocumentChunk(IdMixin, Base):
    """A retrievable section of a knowledge-base document.

    org_id is duplicated from the document on purpose: every retrieval query filters on it
    directly, so tenant isolation in the vector search doesn't depend on a join."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        Index(
            "ix_document_chunks_embedding", "embedding", postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("ix_document_chunks_tsv", "tsv", postgresql_using="gin"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(nullable=False)
    section: Mapped[str | None] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # The model that produced the vector. Queries only compare vectors from the same model.
    embedding_model: Mapped[str] = mapped_column(String(80), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM), nullable=False)
    tsv: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', coalesce(section, '') || ' ' || content)",
                           persisted=True)
    )

    document: Mapped[Document] = relationship(lazy="joined")


class Extraction(IdMixin, TimestampMixin, OrgScopedMixin, Base):
    """AI extraction of a quotation document, awaiting human review.

    `original_data` is the validated AI output exactly as produced (kept for audit);
    `data` is the current version, which a reviewer may correct. `computed` holds totals
    recalculated by services.pricing and `issues` the checks run on the data. Confirming creates a
    Quotation; nothing reaches the procurement records without a person confirming it."""

    __tablename__ = "extractions"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    original_data: Mapped[dict | None] = mapped_column(JSONB)
    data: Mapped[dict | None] = mapped_column(JSONB)
    computed: Mapped[dict | None] = mapped_column(JSONB)
    issues: Mapped[list[dict]] = mapped_column(JSONB, default=list, nullable=False)
    corrected_fields: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("suppliers.id"))
    model: Mapped[str | None] = mapped_column(String(80))
    ai_request_id: Mapped[uuid.UUID | None] = mapped_column()
    error: Mapped[str | None] = mapped_column(String(500))
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_comment: Mapped[str | None] = mapped_column(Text)
    quotation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("quotations.id"))

    document: Mapped[Document] = relationship(lazy="joined")
