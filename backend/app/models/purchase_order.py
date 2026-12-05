import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import IdMixin, OrgScopedMixin, TimestampMixin
from app.models.enums import POStatus
from app.models.purchase_request import PurchaseRequest
from app.models.quotation import Quotation
from app.models.supplier import Supplier


class PurchaseOrder(IdMixin, TimestampMixin, OrgScopedMixin, Base):
    """Created from an approved purchase request and a chosen quotation.

    `quotation_snapshot` freezes the approved quotation (items, prices, terms) at creation time, so
    later edits to the quotation cannot change what was approved. `policy_references` holds the
    policy citations from the AI verification step (filled from phase 6 on)."""

    __tablename__ = "purchase_orders"
    __table_args__ = (UniqueConstraint("org_id", "number"),)

    number: Mapped[str] = mapped_column(String(30), nullable=False)  # PO-2026-0001, per org
    purchase_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("purchase_requests.id"), index=True, nullable=False
    )
    quotation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("quotations.id"), nullable=False)
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("suppliers.id"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), default=POStatus.PENDING_APPROVAL, index=True, nullable=False
    )

    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    shipping_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    quotation_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    policy_references: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    notes: Mapped[str | None] = mapped_column(String(1000))

    expected_delivery_date: Mapped[date | None] = mapped_column(Date)
    delivered_on: Mapped[date | None] = mapped_column(Date)

    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    purchase_request: Mapped[PurchaseRequest] = relationship(lazy="joined")
    quotation: Mapped[Quotation] = relationship()
    supplier: Mapped[Supplier] = relationship(lazy="joined")
