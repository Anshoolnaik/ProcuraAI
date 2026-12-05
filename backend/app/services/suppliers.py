"""Supplier performance metrics, derived from purchase orders that have actually been delivered."""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import POStatus
from app.models.purchase_order import PurchaseOrder
from app.models.supplier import Supplier


def refresh_performance(db: Session, supplier: Supplier) -> None:
    """Recompute on-time rate and average delay from delivered POs with an expected date."""
    rows = db.execute(
        select(PurchaseOrder.expected_delivery_date, PurchaseOrder.delivered_on).where(
            PurchaseOrder.supplier_id == supplier.id,
            PurchaseOrder.org_id == supplier.org_id,
            PurchaseOrder.status == POStatus.DELIVERED,
            PurchaseOrder.expected_delivery_date.is_not(None),
            PurchaseOrder.delivered_on.is_not(None),
        )
    ).all()
    if not rows:
        return
    delays = [max(0, (delivered - expected).days) for expected, delivered in rows]
    on_time = sum(1 for d in delays if d == 0)
    supplier.completed_orders = len(rows)
    supplier.on_time_delivery_rate = (Decimal(on_time) / Decimal(len(rows))).quantize(
        Decimal("0.0001")
    )
    supplier.avg_delivery_delay_days = (Decimal(sum(delays)) / Decimal(len(rows))).quantize(
        Decimal("0.01")
    )
