import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.agents.extraction import ExtractedQuotation


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UploaderBrief(ORM):
    id: uuid.UUID
    full_name: str


class DocumentOut(ORM):
    id: uuid.UUID
    kind: str
    title: str
    filename: str
    content_type: str
    size_bytes: int
    page_count: int | None
    status: str
    error: str | None
    chunk_count: int
    purchase_request_id: uuid.UUID | None
    supplier_id: uuid.UUID | None
    injection_findings: list[dict]
    uploaded_by: UploaderBrief
    created_at: datetime


class DocumentDetail(DocumentOut):
    text: str
    latest_extraction_id: uuid.UUID | None = None
    latest_extraction_status: str | None = None


class Issue(BaseModel):
    severity: Literal["error", "warning", "info"]
    code: str
    message: str
    field: str | None


class ExtractionOut(ORM):
    id: uuid.UUID
    document_id: uuid.UUID
    status: str
    data: dict | None
    original_data: dict | None
    computed: dict | None
    issues: list[Issue]
    corrected_fields: list[str]
    supplier_id: uuid.UUID | None
    model: str | None
    error: str | None
    quotation_id: uuid.UUID | None
    review_comment: str | None
    reviewed_at: datetime | None
    created_at: datetime


class ExtractionUpdate(BaseModel):
    data: ExtractedQuotation | None = None
    supplier_id: uuid.UUID | None = None


class ExtractionConfirm(BaseModel):
    purchase_request_id: uuid.UUID | None = None
    comment: str | None = Field(default=None, max_length=2000)


class ExtractionReject(BaseModel):
    comment: str = Field(min_length=1, max_length=2000)


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


class CitationOut(BaseModel):
    source_id: str
    document_id: str
    document_title: str
    section: str | None
    quote: str
    verified: bool


class SourceOut(BaseModel):
    source_id: str
    document_id: uuid.UUID
    document_title: str
    section: str | None
    excerpt: str
    score: float
    semantic_rank: int | None
    lexical_rank: int | None


class AnswerOut(BaseModel):
    answer: str
    confidence: str
    insufficient_context: bool
    citations: list[CitationOut]
    sources: list[SourceOut]
    warnings: list[str]
    model: str | None
    latency_ms: int | None
