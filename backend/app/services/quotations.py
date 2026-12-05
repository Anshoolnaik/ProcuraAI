"""Quotation creation/update. Totals always come from services.pricing."""
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.db.tenant import TenantContext, get_scoped_or_404
from app.models.enums import PRStatus, QuotationStatus, SupplierStatus
from app.models.purchase_request import PurchaseRequest
from app.models.quotation import Quotation, QuotationItem
from app.models.supplier import Supplier
from app.services.pricing import LineInput, PricingError, price_lines

# A quotation can be attached to a request that is being worked on, not one that is finished.
QUOTABLE_PR_STATES = {PRStatus.SUBMITTED, PRStatus.UNDER_REVIEW, PRStatus.APPROVED}


def apply_lines(quotation: Quotation, items: list[dict], shipping_cost: Decimal) -> None:
    """Replace the quotation's items and recompute every total deterministically."""
    try:
        totals = price_lines(
            [LineInput(i["quantity"], i["unit_price"], i.get("tax_rate") or Decimal("0"))
             for i in items],
            shipping_cost,
        )
    except PricingError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e

    quotation.items = [
        QuotationItem(
            position=pos,
            product_name=i["product_name"],
            quantity=i["quantity"],
            unit=i.get("unit") or "unit",
            unit_price=i["unit_price"],
            tax_rate=i.get("tax_rate") or Decimal("0"),
            line_total=line.line_total,
            available=i.get("available", True),
            notes=i.get("notes"),
        )
        for pos, (i, line) in enumerate(zip(items, totals.lines, strict=True))
    ]
    quotation.subtotal = totals.subtotal
    quotation.tax_total = totals.tax_total
    quotation.shipping_cost = totals.shipping_cost
    quotation.total = totals.total


def validate_links(
    db: Session, ctx: TenantContext, supplier_id, purchase_request_id, currency: str
) -> tuple[Supplier, PurchaseRequest | None]:
    """Supplier and request must belong to the caller's org (404 otherwise) and be usable."""
    supplier = get_scoped_or_404(db, Supplier, supplier_id, ctx)
    if supplier.status == SupplierStatus.BLOCKED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Supplier is blocked")
    pr = None
    if purchase_request_id is not None:
        pr = get_scoped_or_404(db, PurchaseRequest, purchase_request_id, ctx)
        if PRStatus(pr.status) not in QUOTABLE_PR_STATES:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"Cannot attach quotations to a '{pr.status}' request"
            )
        if pr.currency != currency:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Quotation currency {currency} does not match request currency {pr.currency}",
            )
    return supplier, pr


def is_expired(quotation: Quotation, today: date | None = None) -> bool:
    today = today or date.today()
    return quotation.valid_until is not None and quotation.valid_until < today


def ensure_editable(quotation: Quotation) -> None:
    if quotation.status != QuotationStatus.RECEIVED:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"A '{quotation.status}' quotation cannot be edited"
        )
