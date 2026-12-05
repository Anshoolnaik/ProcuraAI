"""Purchase order lifecycle.

    (approved PR + quotation) --create--> pending_approval --approve--> issued --deliver--> delivered
                                                 \\--reject--> cancelled

A Procurement Manager prepares the PO; an Approver (a different person) issues it. Issuing marks the
chosen quotation accepted, the competing ones rejected, and the request 'ordered'.
"""
from datetime import UTC, date, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.tenant import TenantContext, get_scoped_or_404
from app.models.enums import (
    EntityType, POStatus, PRStatus, QuotationStatus, SupplierStatus,
)
from app.models.purchase_order import PurchaseOrder
from app.models.purchase_request import PurchaseRequest
from app.models.quotation import Quotation
from app.services.common import next_number, record_event
from app.services.quotations import is_expired
from app.services.suppliers import refresh_performance


def snapshot_quotation(q: Quotation) -> dict:
    """Frozen copy of what was approved. Money as strings so JSON keeps exact decimals."""
    return {
        "quotation_id": str(q.id),
        "reference": q.reference,
        "supplier": {"id": str(q.supplier.id), "name": q.supplier.name, "email": q.supplier.email},
        "quote_date": q.quote_date.isoformat() if q.quote_date else None,
        "valid_until": q.valid_until.isoformat() if q.valid_until else None,
        "currency": q.currency,
        "items": [
            {
                "product_name": i.product_name, "quantity": str(i.quantity), "unit": i.unit,
                "unit_price": str(i.unit_price), "tax_rate": str(i.tax_rate),
                "line_total": str(i.line_total),
            }
            for i in q.items
        ],
        "subtotal": str(q.subtotal), "tax_total": str(q.tax_total),
        "shipping_cost": str(q.shipping_cost), "total": str(q.total),
        "delivery_days": q.delivery_days, "payment_terms": q.payment_terms,
        "warranty": q.warranty, "terms_conditions": q.terms_conditions,
    }


def create_purchase_order(
    db: Session,
    ctx: TenantContext,
    *,
    purchase_request_id,
    quotation_id,
    notes: str | None = None,
    expected_delivery_date: date | None = None,
    policy_references: list[dict] | None = None,
) -> PurchaseOrder:
    pr = get_scoped_or_404(db, PurchaseRequest, purchase_request_id, ctx)
    quotation = get_scoped_or_404(db, Quotation, quotation_id, ctx)

    if pr.status != PRStatus.APPROVED:
        raise HTTPException(status.HTTP_409_CONFLICT, "The purchase request must be approved first")
    if quotation.purchase_request_id != pr.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Quotation is not for this purchase request")
    if quotation.status != QuotationStatus.RECEIVED:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Quotation is '{quotation.status}'")
    if is_expired(quotation):
        raise HTTPException(status.HTTP_409_CONFLICT, "Quotation has expired")
    if quotation.supplier.status != SupplierStatus.ACTIVE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Supplier is not active")
    open_po = db.scalar(
        select(PurchaseOrder.id).where(
            PurchaseOrder.org_id == ctx.org_id,
            PurchaseOrder.purchase_request_id == pr.id,
            PurchaseOrder.status != POStatus.CANCELLED,
        )
    )
    if open_po is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A purchase order already exists for this request")

    if expected_delivery_date is None and quotation.delivery_days is not None:
        expected_delivery_date = date.today() + timedelta(days=quotation.delivery_days)

    po = PurchaseOrder(
        org_id=ctx.org_id,
        number=next_number(db, PurchaseOrder, ctx, "PO"),
        purchase_request_id=pr.id,
        quotation_id=quotation.id,
        supplier_id=quotation.supplier_id,
        currency=quotation.currency,
        subtotal=quotation.subtotal,
        tax_total=quotation.tax_total,
        shipping_cost=quotation.shipping_cost,
        total=quotation.total,
        quotation_snapshot=snapshot_quotation(quotation),
        policy_references=policy_references or [],
        notes=notes,
        expected_delivery_date=expected_delivery_date,
        created_by_id=ctx.user_id,
    )
    db.add(po)
    db.flush()
    record_event(
        db, ctx, entity_type=EntityType.PURCHASE_ORDER, entity_id=po.id, action="created",
        to_status=POStatus.PENDING_APPROVAL, comment=notes,
    )
    db.commit()
    return po


def approve_purchase_order(
    db: Session, ctx: TenantContext, po: PurchaseOrder, comment: str | None
) -> PurchaseOrder:
    _require_status(po, POStatus.PENDING_APPROVAL)
    if po.created_by_id == ctx.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot approve a PO you prepared")

    po.status = POStatus.ISSUED
    po.approved_by_id = ctx.user_id
    po.issued_at = datetime.now(UTC)

    # Chosen quotation accepted, competitors rejected, request moves to 'ordered'.
    for q in db.scalars(
        select(Quotation).where(
            Quotation.org_id == ctx.org_id,
            Quotation.purchase_request_id == po.purchase_request_id,
            Quotation.status == QuotationStatus.RECEIVED,
        )
    ):
        q.status = QuotationStatus.ACCEPTED if q.id == po.quotation_id else QuotationStatus.REJECTED
    pr = po.purchase_request
    old_pr_status = pr.status
    pr.status = PRStatus.ORDERED

    record_event(
        db, ctx, entity_type=EntityType.PURCHASE_ORDER, entity_id=po.id, action="approved",
        from_status=POStatus.PENDING_APPROVAL, to_status=POStatus.ISSUED, comment=comment,
    )
    record_event(
        db, ctx, entity_type=EntityType.PURCHASE_REQUEST, entity_id=pr.id, action="ordered",
        from_status=old_pr_status, to_status=PRStatus.ORDERED, comment=f"PO {po.number} issued",
    )
    db.commit()
    return po


def reject_purchase_order(
    db: Session, ctx: TenantContext, po: PurchaseOrder, comment: str | None
) -> PurchaseOrder:
    _require_status(po, POStatus.PENDING_APPROVAL)
    if not (comment and comment.strip()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A comment is required")
    po.status = POStatus.CANCELLED
    record_event(
        db, ctx, entity_type=EntityType.PURCHASE_ORDER, entity_id=po.id, action="rejected",
        from_status=POStatus.PENDING_APPROVAL, to_status=POStatus.CANCELLED, comment=comment,
    )
    db.commit()
    return po


def mark_delivered(
    db: Session, ctx: TenantContext, po: PurchaseOrder, delivered_on: date
) -> PurchaseOrder:
    _require_status(po, POStatus.ISSUED)
    if po.issued_at and delivered_on < po.issued_at.date():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Delivery precedes issue date")
    po.status = POStatus.DELIVERED
    po.delivered_on = delivered_on
    record_event(
        db, ctx, entity_type=EntityType.PURCHASE_ORDER, entity_id=po.id, action="delivered",
        from_status=POStatus.ISSUED, to_status=POStatus.DELIVERED,
    )
    db.flush()
    refresh_performance(db, po.supplier)
    db.commit()
    return po


def get_po_or_404(db: Session, ctx: TenantContext, po_id) -> PurchaseOrder:
    return get_scoped_or_404(db, PurchaseOrder, po_id, ctx)


def _require_status(po: PurchaseOrder, expected: POStatus) -> None:
    if po.status != expected:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Purchase order is '{po.status}', expected '{expected}'"
        )
