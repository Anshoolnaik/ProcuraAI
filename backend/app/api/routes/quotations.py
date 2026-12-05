import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select

from app.api.deps import DB, tenant
from app.core.permissions import Permission
from app.db.tenant import TenantContext, get_scoped_or_404, scoped
from app.models.enums import QuotationSource, QuotationStatus
from app.models.quotation import Quotation
from app.schemas.procurement import (
    Page, QuotationCreate, QuotationDetail, QuotationOut, QuotationUpdate,
)
from app.services import quotations as svc

router = APIRouter(prefix="/quotations", tags=["quotations"])

Reader = Annotated[TenantContext, Depends(tenant(Permission.QUOTATION_READ))]
Manager = Annotated[TenantContext, Depends(tenant(Permission.QUOTATION_MANAGE))]


@router.get("", response_model=Page[QuotationOut])
def list_quotations(
    db: DB,
    ctx: Reader,
    purchase_request_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
    status_: Annotated[QuotationStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    stmt = scoped(Quotation, ctx)
    if purchase_request_id:
        stmt = stmt.where(Quotation.purchase_request_id == purchase_request_id)
    if supplier_id:
        stmt = stmt.where(Quotation.supplier_id == supplier_id)
    if status_:
        stmt = stmt.where(Quotation.status == status_)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(Quotation.created_at.desc(), Quotation.id).limit(limit).offset(offset)
    ).unique().all()
    return {"items": items, "total": total}


@router.post("", response_model=QuotationDetail, status_code=status.HTTP_201_CREATED)
def create_quotation(body: QuotationCreate, db: DB, ctx: Manager) -> Quotation:
    svc.validate_links(db, ctx, body.supplier_id, body.purchase_request_id, body.currency)
    quotation = Quotation(
        org_id=ctx.org_id,
        source=QuotationSource.MANUAL,
        **body.model_dump(exclude={"items", "shipping_cost"}),
    )
    svc.apply_lines(quotation, [i.model_dump() for i in body.items], body.shipping_cost)
    db.add(quotation)
    db.commit()
    db.refresh(quotation)
    return quotation


@router.get("/{quotation_id}", response_model=QuotationDetail)
def get_quotation(quotation_id: uuid.UUID, db: DB, ctx: Reader) -> Quotation:
    return get_scoped_or_404(db, Quotation, quotation_id, ctx)


@router.patch("/{quotation_id}", response_model=QuotationDetail)
def update_quotation(
    quotation_id: uuid.UUID, body: QuotationUpdate, db: DB, ctx: Manager
) -> Quotation:
    """Used for human correction of (AI-)extracted data. Totals are recomputed every time."""
    quotation = get_scoped_or_404(db, Quotation, quotation_id, ctx)
    svc.ensure_editable(quotation)
    changes = body.model_dump(exclude_unset=True, exclude={"items", "shipping_cost"})
    for field, value in changes.items():
        setattr(quotation, field, value)
    items = (
        [i.model_dump() for i in body.items] if body.items is not None
        else [
            {"product_name": i.product_name, "quantity": i.quantity, "unit": i.unit,
             "unit_price": i.unit_price, "tax_rate": i.tax_rate, "available": i.available,
             "notes": i.notes}
            for i in quotation.items
        ]
    )
    shipping = body.shipping_cost if body.shipping_cost is not None else quotation.shipping_cost
    svc.apply_lines(quotation, items, shipping)
    db.commit()
    db.refresh(quotation)
    return quotation
