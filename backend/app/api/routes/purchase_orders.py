import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select

from app.api.deps import DB, tenant
from app.core.permissions import Permission
from app.db.tenant import TenantContext, scoped
from app.models.enums import POStatus
from app.models.purchase_order import PurchaseOrder
from app.schemas.procurement import (
    Page, POCreate, PODecisionIn, PODeliveryIn, PODetail, POOut,
)
from app.services import purchase_orders as svc
from app.services.common import list_events

router = APIRouter(prefix="/purchase-orders", tags=["purchase orders"])

Reader = Annotated[TenantContext, Depends(tenant(Permission.PO_READ))]
Creator = Annotated[TenantContext, Depends(tenant(Permission.PO_CREATE))]
Approver = Annotated[TenantContext, Depends(tenant(Permission.PO_APPROVE))]


def _detail(db, ctx: TenantContext, po: PurchaseOrder) -> PODetail:
    out = PODetail.model_validate(po)
    out.events = list_events(db, ctx, po.id)
    return out


@router.get("", response_model=Page[POOut])
def list_purchase_orders(
    db: DB,
    ctx: Reader,
    status_: Annotated[POStatus | None, Query(alias="status")] = None,
    supplier_id: uuid.UUID | None = None,
    purchase_request_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    stmt = scoped(PurchaseOrder, ctx)
    if status_:
        stmt = stmt.where(PurchaseOrder.status == status_)
    if supplier_id:
        stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)
    if purchase_request_id:
        stmt = stmt.where(PurchaseOrder.purchase_request_id == purchase_request_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(PurchaseOrder.created_at.desc(), PurchaseOrder.id).limit(limit).offset(offset)
    ).unique().all()
    return {"items": items, "total": total}


@router.post("", response_model=PODetail, status_code=status.HTTP_201_CREATED)
def create_purchase_order(body: POCreate, db: DB, ctx: Creator) -> PODetail:
    po = svc.create_purchase_order(db, ctx, **body.model_dump())
    return _detail(db, ctx, po)


@router.get("/{po_id}", response_model=PODetail)
def get_purchase_order(po_id: uuid.UUID, db: DB, ctx: Reader) -> PODetail:
    return _detail(db, ctx, svc.get_po_or_404(db, ctx, po_id))


@router.post("/{po_id}/approve", response_model=PODetail)
def approve_purchase_order(po_id: uuid.UUID, body: PODecisionIn, db: DB, ctx: Approver) -> PODetail:
    po = svc.approve_purchase_order(db, ctx, svc.get_po_or_404(db, ctx, po_id), body.comment)
    return _detail(db, ctx, po)


@router.post("/{po_id}/reject", response_model=PODetail)
def reject_purchase_order(po_id: uuid.UUID, body: PODecisionIn, db: DB, ctx: Approver) -> PODetail:
    po = svc.reject_purchase_order(db, ctx, svc.get_po_or_404(db, ctx, po_id), body.comment)
    return _detail(db, ctx, po)


@router.post("/{po_id}/deliver", response_model=PODetail)
def mark_delivered(po_id: uuid.UUID, body: PODeliveryIn, db: DB, ctx: Creator) -> PODetail:
    po = svc.mark_delivered(db, ctx, svc.get_po_or_404(db, ctx, po_id), body.delivered_on)
    return _detail(db, ctx, po)
