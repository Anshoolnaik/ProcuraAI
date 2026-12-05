"""Validated outputs of each workflow stage. A stage's output is checked against its model before it
is stored, and again when it is loaded for reuse, so later stages only ever see well-formed data.
Money is carried as strings (exact decimals)."""
import uuid
from typing import Literal

from pydantic import BaseModel, Field


class ValidateOutput(BaseModel):
    purchase_request_number: str
    estimated_budget: str
    currency: str
    priority: str
    needed_by: str | None
    quotation_ids: list[uuid.UUID]
    quotation_document_ids: list[uuid.UUID]


class ExtractedDocument(BaseModel):
    document_id: uuid.UUID
    title: str
    extraction_id: uuid.UUID | None
    status: str  # needs_review | confirmed | rejected | failed
    injection_flagged: bool


class ExtractOutput(BaseModel):
    documents: list[ExtractedDocument]
    awaiting_review: list[uuid.UUID] = Field(default_factory=list)  # extraction ids
    newly_extracted: int = 0


class CandidateScore(BaseModel):
    quotation_id: uuid.UUID
    supplier_id: uuid.UUID
    supplier_name: str
    reference: str | None
    total: str
    delivery_days: int | None
    payment_terms: str | None
    payment_terms_days: int | None
    warranty: str | None
    availability: str          # 0..1
    performance: str           # 0..1
    criteria: dict[str, str]   # criterion -> score 0..1
    weighted_score: str        # 0..100
    rank: int
    eligible: bool
    disqualifications: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    injection_flagged: bool = False


class ComparisonOutput(BaseModel):
    weights: dict[str, str]
    candidates: list[CandidateScore]
    lowest_total: str | None
    average_total: str | None


class PolicyCitation(BaseModel):
    document_id: uuid.UUID
    document_title: str
    section: str | None
    excerpt: str


class PolicyCheck(BaseModel):
    code: str
    title: str
    quotation_id: uuid.UUID | None = None  # None = applies to the whole request
    supplier_name: str | None = None
    outcome: Literal["pass", "fail", "warning", "info"]
    detail: str
    citation: PolicyCitation | None = None


class AIPolicyFinding(BaseModel):
    quotation_id: uuid.UUID
    supplier_name: str
    concern: str
    severity: Literal["high", "medium", "low"]
    citation: PolicyCitation | None
    quote: str | None
    verified: bool


class PolicyOutput(BaseModel):
    checks: list[PolicyCheck]
    ai_findings: list[AIPolicyFinding] = Field(default_factory=list)
    compliant_quotation_ids: list[uuid.UUID]
    ai_review_error: str | None = None


class RecommendOutput(BaseModel):
    recommended_quotation_id: uuid.UUID | None
    supplier_name: str | None
    total: str | None
    weighted_score: str | None
    estimated_savings: str | None
    requires_director_approval: bool
    reasons: list[str]
    blockers: list[str]
    explanation: str
    explanation_source: Literal["ai", "template"]
    explanation_note: str | None = None


class ApprovalOutput(BaseModel):
    action: Literal["approve", "reject"]
    quotation_id: uuid.UUID | None
    overridden: bool
    decided_by_id: uuid.UUID
    decided_by_name: str
    comment: str | None
    decided_at: str


class FinalizeOutput(BaseModel):
    purchase_order_id: uuid.UUID | None
    purchase_order_number: str | None
    note: str


STAGES: list[tuple[str, str, type[BaseModel]]] = [
    ("validate", "Check the request", ValidateOutput),
    ("extract", "Read quotation documents", ExtractOutput),
    ("compare", "Score suppliers", ComparisonOutput),
    ("policy", "Verify policies", PolicyOutput),
    ("recommend", "Recommend", RecommendOutput),
    ("approval", "Human approval", ApprovalOutput),
    ("finalize", "Prepare purchase order", FinalizeOutput),
]
STAGE_MODELS = {name: model for name, _, model in STAGES}
STAGE_LABELS = {name: label for name, label, _ in STAGES}
