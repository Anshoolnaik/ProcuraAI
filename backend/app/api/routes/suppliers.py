import uuid
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import exists, func, or_, select

from app.api.deps import DB, tenant
from app.core.permissions import Permission
from app.db.tenant import TenantContext, get_scoped_or_404, scoped
from app.models.enums import POStatus, QuotationStatus, SupplierStatus
from app.models.purchase_order import PurchaseOrder
from app.models.quotation import Quotation
from app.models.supplier import Supplier, SupplierProduct
from app.schemas.procurement import (
    Page, QuotationOut, SupplierComparison, SupplierComparisonRow, SupplierCreate,
    SupplierDetail, SupplierOut, SupplierUpdate,
)

router = APIRouter(prefix="/suppliers", tags=["suppliers"])

Reader = Annotated[TenantContext, Depends(tenant(Permission.SUPPLIER_READ))]
Manager = Annotated[TenantContext, Depends(tenant(Permission.SUPPLIER_MANAGE))]
QuoteReader = Annotated[TenantContext, Depends(tenant(Permission.QUOTATION_READ))]

SORTS = {
    "name": Supplier.name.asc(),
    "rating": Supplier.rating.desc(),
    "on_time": Supplier.on_time_delivery_rate.desc(),
    "newest": Supplier.created_at.desc(),
}


@router.get("", response_model=Page[SupplierOut])
def list_suppliers(
    db: DB,
    ctx: Reader,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category: Annotated[str | None, Query(max_length=100)] = None,
    status_: Annotated[SupplierStatus | None, Query(alias="status")] = None,
    min_rating: Annotated[Decimal | None, Query(ge=0, le=5)] = None,
    sort: Literal["name", "rating", "on_time", "newest"] = "name",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    stmt = scoped(Supplier, ctx)
    if q:
        like = f"%{q}%"
        product_match = exists().where(
            SupplierProduct.supplier_id == Supplier.id, SupplierProduct.name.ilike(like)
        )
        stmt = stmt.where(or_(
            Supplier.name.ilike(like), Supplier.contact_name.ilike(like),
            Supplier.email.ilike(like), product_match,
        ))
    if category:
        stmt = stmt.where(Supplier.categories.contains([category]))
    if status_:
        stmt = stmt.where(Supplier.status == status_)
    if min_rating is not None:
        stmt = stmt.where(Supplier.rating >= min_rating)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(SORTS[sort], Supplier.id).limit(limit).offset(offset)).all()
    return {"items": items, "total": total}


@router.get("/categories", response_model=list[str])
def list_categories(db: DB, ctx: Reader) -> list[str]:
    cats = (
        select(func.jsonb_array_elements_text(Supplier.categories).label("category"))
        .where(Supplier.org_id == ctx.org_id)
        .subquery()
    )
    return list(db.scalars(select(cats.c.category).distinct().order_by(cats.c.category)))


@router.get("/compare", response_model=SupplierComparison)
def compare_suppliers(
    db: DB, ctx: QuoteReader, ids: Annotated[list[uuid.UUID], Query(min_length=2, max_length=5)]
) -> dict:
    """Side-by-side facts for 2-5 suppliers. Purely factual aggregates; the AI-weighted
    recommendation for a specific purchase request is a separate feature (phase 7)."""
    suppliers = db.scalars(scoped(Supplier, ctx).where(Supplier.id.in_(ids))).all()
    if len(suppliers) != len(set(ids)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Supplier not found")

    quote_stats = {
        sid: (n, accepted, avg_days)
        for sid, n, accepted, avg_days in db.execute(
            select(
                Quotation.supplier_id, func.count(),
                func.count().filter(Quotation.status == QuotationStatus.ACCEPTED),
                func.avg(Quotation.delivery_days),
            )
            .where(Quotation.org_id == ctx.org_id, Quotation.supplier_id.in_(ids))
            .group_by(Quotation.supplier_id)
        ).all()
    }
    spend = dict(db.execute(
        select(PurchaseOrder.supplier_id, func.sum(PurchaseOrder.total))
        .where(
            PurchaseOrder.org_id == ctx.org_id, PurchaseOrder.supplier_id.in_(ids),
            PurchaseOrder.status.in_([POStatus.ISSUED, POStatus.DELIVERED]),
        )
        .group_by(PurchaseOrder.supplier_id)
    ).all())

    rows = []
    for s in suppliers:
        n, accepted, avg_days = quote_stats.get(s.id, (0, 0, None))
        rows.append(SupplierComparisonRow(
            supplier=SupplierOut.model_validate(s),
            quotation_count=n,
            accepted_quotation_count=accepted,
            avg_quoted_delivery_days=round(Decimal(avg_days), 1) if avg_days is not None else None,
            total_spend=spend.get(s.id) or Decimal("0"),
        ))

    def best(key, reverse: bool):
        candidates = [r for r in rows if key(r) is not None]
        if not candidates:
            return None
        return (max if reverse else min)(candidates, key=key).supplier.id

    return {
        "suppliers": rows,
        "best": {
            "rating": best(lambda r: r.supplier.rating, True),
            "on_time_delivery_rate": best(lambda r: r.supplier.on_time_delivery_rate, True),
            "avg_delivery_delay_days": best(lambda r: r.supplier.avg_delivery_delay_days, False),
            "payment_terms_days": best(lambda r: r.supplier.payment_terms_days, True),
            "avg_quoted_delivery_days": best(lambda r: r.avg_quoted_delivery_days, False),
        },
    }


@router.post("", response_model=SupplierDetail, status_code=status.HTTP_201_CREATED)
def create_supplier(body: SupplierCreate, db: DB, ctx: Manager) -> Supplier:
    data = body.model_dump(exclude={"products"})
    supplier = Supplier(org_id=ctx.org_id, **data)
    supplier.products = [SupplierProduct(**p.model_dump()) for p in body.products]
    db.add(supplier)
    db.commit()
    return supplier


@router.get("/{supplier_id}", response_model=SupplierDetail)
def get_supplier(supplier_id: uuid.UUID, db: DB, ctx: Reader) -> Supplier:
    return get_scoped_or_404(db, Supplier, supplier_id, ctx)


@router.patch("/{supplier_id}", response_model=SupplierDetail)
def update_supplier(
    supplier_id: uuid.UUID, body: SupplierUpdate, db: DB, ctx: Manager
) -> Supplier:
    supplier = get_scoped_or_404(db, Supplier, supplier_id, ctx)
    changes = body.model_dump(exclude_unset=True, exclude={"products"})
    for field, value in changes.items():
        setattr(supplier, field, value)
    if body.products is not None:
        supplier.products = [SupplierProduct(**p.model_dump()) for p in body.products]
    db.commit()
    return supplier


@router.get("/{supplier_id}/quotations", response_model=list[QuotationOut])
def supplier_quotation_history(supplier_id: uuid.UUID, db: DB, ctx: QuoteReader) -> list[Quotation]:
    get_scoped_or_404(db, Supplier, supplier_id, ctx)
    return list(db.scalars(
        scoped(Quotation, ctx).where(Quotation.supplier_id == supplier_id)
        .order_by(Quotation.created_at.desc())
    ))
