"""Documents: upload, list, view, download, re-index, and run AI extraction on quotations."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.agents.extraction import (
    OPERATION as EXTRACTION_OP, match_supplier, review_extraction, run_extraction,
)
from app.ai.client import AICallContext
from app.ai.errors import AIError
from app.api.deps import DB, tenant
from app.core.permissions import Permission
from app.db.tenant import TenantContext, get_scoped_or_404
from app.models.document import Document, Extraction
from app.models.enums import KNOWLEDGE_KINDS, DocumentKind, EntityType, ExtractionStatus
from app.models.purchase_request import PurchaseRequest
from app.models.supplier import Supplier
from app.schemas.documents import DocumentDetail, DocumentOut, ExtractionOut
from app.services import documents as files
from app.services.common import record_event
from app.services.knowledge import ingest_document
from app.services.purchase_requests import get_visible_or_404, visible_requests

router = APIRouter(prefix="/documents", tags=["documents"])

Uploader = Annotated[TenantContext, Depends(tenant(
    Permission.DOCUMENT_UPLOAD, Permission.KB_MANAGE, Permission.QUOTATION_MANAGE))]
Reader = Annotated[TenantContext, Depends(tenant(
    Permission.QUOTATION_READ, Permission.KB_QUERY, Permission.PR_READ_OWN, Permission.PR_READ_ALL))]
Extractor = Annotated[TenantContext, Depends(tenant(Permission.QUOTATION_MANAGE))]
KBManager = Annotated[TenantContext, Depends(tenant(Permission.KB_MANAGE))]

# Permission needed to upload each kind of document
UPLOAD_PERMISSION = {
    DocumentKind.QUOTATION: Permission.QUOTATION_MANAGE,
    DocumentKind.POLICY: Permission.KB_MANAGE,
    DocumentKind.CONTRACT: Permission.KB_MANAGE,
    DocumentKind.GUIDELINE: Permission.KB_MANAGE,
    DocumentKind.SUPPORTING: Permission.DOCUMENT_UPLOAD,
}


def readable(ctx: TenantContext, db: Session):
    """Documents this user may see: quotations need quotation:read, knowledge documents need
    kb:query, supporting documents follow the visibility of their purchase request."""
    conditions = []
    if ctx.can(Permission.QUOTATION_READ):
        conditions.append(Document.kind == DocumentKind.QUOTATION)
    if ctx.can(Permission.KB_QUERY):
        conditions.append(Document.kind.in_(KNOWLEDGE_KINDS))
    visible_prs = visible_requests(ctx).with_only_columns(PurchaseRequest.id)
    conditions.append((Document.kind == DocumentKind.SUPPORTING)
                      & Document.purchase_request_id.in_(visible_prs))
    return select(Document).where(Document.org_id == ctx.org_id, or_(*conditions))


def get_readable_or_404(db: Session, ctx: TenantContext, doc_id: uuid.UUID) -> Document:
    doc = db.scalar(readable(ctx, db).where(Document.id == doc_id))
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return doc


def _ai_ctx(ctx: TenantContext, operation: str) -> AICallContext:
    return AICallContext(org_id=ctx.org_id, user_id=ctx.user_id, operation=operation)


@router.post("", response_model=DocumentDetail, status_code=status.HTTP_201_CREATED)
def upload_document(
    db: DB, ctx: Uploader,
    file: Annotated[UploadFile, File()],
    kind: Annotated[DocumentKind, Form()],
    title: Annotated[str | None, Form(max_length=300)] = None,
    purchase_request_id: Annotated[uuid.UUID | None, Form()] = None,
    supplier_id: Annotated[uuid.UUID | None, Form()] = None,
) -> Document:
    needed = UPLOAD_PERMISSION[kind]
    if not ctx.can(needed):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing permission: {needed}")
    if purchase_request_id:
        get_visible_or_404(db, ctx, purchase_request_id)
    if supplier_id:
        get_scoped_or_404(db, Supplier, supplier_id, ctx)

    parsed = files.parse_upload(file)
    doc = Document(
        id=uuid.uuid4(), org_id=ctx.org_id, kind=kind, title=(title or parsed.filename)[:300],
        filename=parsed.filename, content_type=parsed.content_type, size_bytes=len(parsed.data),
        sha256=parsed.sha256, storage_path="", text=parsed.text, page_count=parsed.page_count,
        injection_findings=parsed.injection_findings, purchase_request_id=purchase_request_id,
        supplier_id=supplier_id, uploaded_by_id=ctx.user_id, status="processed",
    )
    doc.storage_path = files.store_file(ctx.org_id, doc.id, parsed)
    db.add(doc)
    db.flush()
    if kind in KNOWLEDGE_KINDS:
        try:
            ingest_document(db, doc, _ai_ctx(ctx, "knowledge_indexing"))
        except AIError as e:
            # Keep the upload; it can be re-indexed once the AI service is back.
            doc.status, doc.error = "failed", f"Indexing failed: {e.public_message}"
    db.commit()
    return doc


@router.get("", response_model=list[DocumentOut])
def list_documents(
    db: DB, ctx: Reader,
    kind: list[DocumentKind] | None = Query(default=None),
    purchase_request_id: uuid.UUID | None = None,
) -> list[DocumentOut]:
    stmt = readable(ctx, db)
    if kind:
        stmt = stmt.where(Document.kind.in_(kind))
    if purchase_request_id:
        stmt = stmt.where(Document.purchase_request_id == purchase_request_id)
    docs = list(db.scalars(stmt.order_by(Document.created_at.desc())).unique())
    # Latest extraction per document, in one query (newest first; first seen wins)
    latest: dict[uuid.UUID, Extraction] = {}
    for ex in db.scalars(select(Extraction).where(
            Extraction.org_id == ctx.org_id, Extraction.document_id.in_([d.id for d in docs]),
    ).order_by(Extraction.created_at.desc())):
        latest.setdefault(ex.document_id, ex)
    out = []
    for d in docs:
        item = DocumentOut.model_validate(d)
        if d.id in latest:
            item.latest_extraction_id = latest[d.id].id
            item.latest_extraction_status = latest[d.id].status
        out.append(item)
    return out


@router.get("/{doc_id}", response_model=DocumentDetail)
def get_document(doc_id: uuid.UUID, db: DB, ctx: Reader) -> DocumentDetail:
    doc = get_readable_or_404(db, ctx, doc_id)
    out = DocumentDetail.model_validate(doc)
    latest = db.scalar(select(Extraction).where(
        Extraction.org_id == ctx.org_id, Extraction.document_id == doc.id,
    ).order_by(Extraction.created_at.desc()))
    out.latest_extraction_id = latest.id if latest else None
    out.latest_extraction_status = latest.status if latest else None
    return out


@router.get("/{doc_id}/file")
def download_document(doc_id: uuid.UUID, db: DB, ctx: Reader) -> FileResponse:
    doc = get_readable_or_404(db, ctx, doc_id)
    path = files.absolute_path(doc.storage_path)
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    # Always a download with our content type: an uploaded file is never rendered inline.
    return FileResponse(path, media_type=doc.content_type, filename=doc.filename,
                        headers={"X-Content-Type-Options": "nosniff"})


@router.post("/{doc_id}/reindex", response_model=DocumentDetail)
def reindex_document(doc_id: uuid.UUID, db: DB, ctx: KBManager) -> Document:
    doc = get_scoped_or_404(db, Document, doc_id, ctx)
    if doc.kind not in KNOWLEDGE_KINDS:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only knowledge-base documents are indexed")
    ingest_document(db, doc, _ai_ctx(ctx, "knowledge_indexing"))
    doc.status, doc.error = "processed", None
    db.commit()
    return doc


@router.post("/{doc_id}/extract", response_model=ExtractionOut)
def extract_quotation(doc_id: uuid.UUID, db: DB, ctx: Extractor) -> Extraction:
    """Runs the extraction agent, then the deterministic checks. The result waits for a person
    to review it; nothing is created in procurement records here."""
    doc = get_scoped_or_404(db, Document, doc_id, ctx)
    if doc.kind != DocumentKind.QUOTATION:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only quotation documents can be extracted")
    extraction = Extraction(org_id=ctx.org_id, document_id=doc.id,
                            status=ExtractionStatus.NEEDS_REVIEW)
    try:
        outcome = run_extraction(doc.text, _ai_ctx(ctx, EXTRACTION_OP))
    except AIError as e:
        extraction.status, extraction.error = ExtractionStatus.FAILED, e.public_message
        db.add(extraction)
        db.commit()
        return extraction
    supplier = match_supplier(db, ctx.org_id, outcome.data)
    computed, issues = review_extraction(outcome.data, supplier, doc.injection_findings)
    data = outcome.data.model_dump()
    extraction.original_data = data
    extraction.data = data
    extraction.computed = computed
    extraction.issues = issues
    extraction.supplier_id = supplier.id if supplier else None
    extraction.model = outcome.result.model
    extraction.ai_request_id = outcome.result.request_id
    if supplier and not doc.supplier_id:
        doc.supplier_id = supplier.id
    db.add(extraction)
    db.flush()
    record_event(db, ctx, entity_type=EntityType.EXTRACTION, entity_id=extraction.id,
                 action="extracted", to_status=extraction.status,
                 comment=f"{len(issues)} check(s) raised by validation")
    db.commit()
    return extraction

