"""Human review of AI extractions: correct, confirm (creates a Quotation) or reject."""
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.agents.extraction import (
    ExtractedQuotation, blocking_issues, match_supplier, review_extraction,
)
from app.api.deps import DB, tenant
from app.core.permissions import Permission
from app.db.tenant import TenantContext, get_scoped_or_404
from app.models.document import Extraction
from app.models.enums import EntityType, ExtractionStatus, QuotationSource
from app.models.quotation import Quotation
from app.models.supplier import Supplier
from app.schemas.documents import (
    ExtractionConfirm, ExtractionOut, ExtractionReject, ExtractionUpdate,
)
from app.services import quotations as quotation_svc
from app.services.common import record_event

router = APIRouter(prefix="/extractions", tags=["extractions"])

Reader = Annotated[TenantContext, Depends(tenant(Permission.QUOTATION_READ))]
Reviewer = Annotated[TenantContext, Depends(tenant(Permission.QUOTATION_MANAGE))]


def _get(db, ctx, extraction_id) -> Extraction:
    return get_scoped_or_404(db, Extraction, extraction_id, ctx)


def _require_open(ex: Extraction) -> None:
    if ex.status != ExtractionStatus.NEEDS_REVIEW:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This extraction is already {ex.status}")


def _changed_fields(original: dict, current: dict) -> list[str]:
    return sorted(k for k in current if original.get(k) != current.get(k))


@router.get("/{extraction_id}", response_model=ExtractionOut)
def get_extraction(extraction_id: uuid.UUID, db: DB, ctx: Reader) -> Extraction:
    return _get(db, ctx, extraction_id)


@router.patch("/{extraction_id}", response_model=ExtractionOut)
def correct_extraction(extraction_id: uuid.UUID, body: ExtractionUpdate, db: DB,
                       ctx: Reviewer) -> Extraction:
    """A reviewer corrects extracted fields and/or links the right supplier. The corrected data
    goes through the same schema validation and checks as AI output; the original AI output is
    kept unchanged for audit."""
    ex = _get(db, ctx, extraction_id)
    _require_open(ex)
    data = body.data or ExtractedQuotation.model_validate(ex.data)
    if body.supplier_id is not None:
        supplier = get_scoped_or_404(db, Supplier, body.supplier_id, ctx)
    elif ex.supplier_id:
        supplier = db.get(Supplier, ex.supplier_id)
    else:
        supplier = match_supplier(db, ctx.org_id, data)
    computed, issues = review_extraction(data, supplier, ex.document.injection_findings)
    ex.data = data.model_dump()
    ex.computed, ex.issues = computed, issues
    ex.supplier_id = supplier.id if supplier else None
    ex.corrected_fields = _changed_fields(ex.original_data or {}, ex.data)
    changes = ex.corrected_fields + (["supplier"] if body.supplier_id else [])
    record_event(db, ctx, entity_type=EntityType.EXTRACTION, entity_id=ex.id, action="corrected",
                 comment="Changed: " + (", ".join(changes) or "nothing"))
    db.commit()
    return ex


@router.post("/{extraction_id}/confirm", response_model=ExtractionOut)
def confirm_extraction(extraction_id: uuid.UUID, body: ExtractionConfirm, db: DB,
                       ctx: Reviewer) -> Extraction:
    """Human confirmation: turns the reviewed data into a Quotation. Blocked while any error-level
    check is open (unknown or blocked supplier, missing prices, expired quote...)."""
    ex = _get(db, ctx, extraction_id)
    _require_open(ex)
    data = ExtractedQuotation.model_validate(ex.data)
    supplier = db.get(Supplier, ex.supplier_id) if ex.supplier_id else None
    computed, issues = review_extraction(data, supplier, ex.document.injection_findings)
    blockers = blocking_issues(issues)
    if blockers:
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "message": "Resolve these before confirming: "
                       + "; ".join(i["message"] for i in blockers),
            "issues": blockers,
        })

    pr_id = body.purchase_request_id or ex.document.purchase_request_id
    quotation_svc.validate_links(db, ctx, supplier.id, pr_id, data.currency)
    terms = "\n".join(t for t in [data.other_terms] if t) or None
    quotation = Quotation(
        org_id=ctx.org_id, supplier_id=supplier.id, purchase_request_id=pr_id,
        reference=data.quotation_reference, quote_date=data.quote_date,
        valid_until=data.valid_until, currency=data.currency,
        delivery_days=data.delivery_days, payment_terms=data.payment_terms,
        payment_terms_days=data.payment_terms_days,
        warranty=data.warranty_text or (f"{data.warranty_months} months"
                                        if data.warranty_months is not None else None),
        terms_conditions=terms, source=QuotationSource.DOCUMENT, document_id=ex.document_id,
    )
    # Totals from the line items via services.pricing, never from the document's stated figures.
    quotation_svc.apply_lines(quotation, [
        {"product_name": i.product_name, "quantity": Decimal(i.quantity), "unit": i.unit or "unit",
         "unit_price": Decimal(i.unit_price),
         "tax_rate": Decimal(i.tax_rate_percent or "0") / 100,
         "available": i.available is not False}
        for i in data.items
    ], Decimal(data.shipping_cost or "0"))
    db.add(quotation)
    db.flush()

    ex.status = ExtractionStatus.CONFIRMED
    ex.quotation_id = quotation.id
    ex.computed, ex.issues = computed, issues
    ex.reviewed_by_id, ex.reviewed_at, ex.review_comment = ctx.user_id, datetime.now(UTC), body.comment
    record_event(db, ctx, entity_type=EntityType.EXTRACTION, entity_id=ex.id, action="confirmed",
                 from_status=ExtractionStatus.NEEDS_REVIEW, to_status=ExtractionStatus.CONFIRMED,
                 comment=body.comment)
    db.commit()
    return ex


@router.post("/{extraction_id}/reject", response_model=ExtractionOut)
def reject_extraction(extraction_id: uuid.UUID, body: ExtractionReject, db: DB,
                      ctx: Reviewer) -> Extraction:
    ex = _get(db, ctx, extraction_id)
    _require_open(ex)
    ex.status = ExtractionStatus.REJECTED
    ex.reviewed_by_id, ex.reviewed_at, ex.review_comment = ctx.user_id, datetime.now(UTC), body.comment
    record_event(db, ctx, entity_type=EntityType.EXTRACTION, entity_id=ex.id, action="rejected",
                 from_status=ExtractionStatus.NEEDS_REVIEW, to_status=ExtractionStatus.REJECTED,
                 comment=body.comment)
    db.commit()
    return ex
