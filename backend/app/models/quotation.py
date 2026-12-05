import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import IdMixin, OrgScopedMixin, TimestampMixin
from app.models.enums import QuotationSource, QuotationStatus
from app.models.supplier import Supplier


class Quotation(IdMixin, TimestampMixin, OrgScopedMixin, Base):
    """A supplier's priced offer. Totals are always computed server-side by services/pricing.py;
    they are never taken from the client or from an LLM."""

    __tablename__ = "quotations"

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("suppliers.id"), index=True, nullable=False
    )
    purchase_request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("purchase_requests.id"), index=True
    )
    reference: Mapped[str | None] = mapped_column(String(80))  # supplier's quote number
    quote_date: Mapped[date | None] = mapped_column(Date)
    valid_until: Mapped[date | None] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3), default="INR", nullable=False)

    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)
    shipping_cost: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0"), nullable=False
    )
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)

    delivery_days: Mapped[int | None] = mapped_column()
    payment_terms: Mapped[str | None] = mapped_column(String(100))
    payment_terms_days: Mapped[int | None] = mapped_column()
    warranty: Mapped[str | None] = mapped_column(String(200))
    terms_conditions: Mapped[str | None] = mapped_column(Text)

    status: Mapped[str] = mapped_column(
        String(20), default=QuotationStatus.RECEIVED, index=True, nullable=False
    )
    source: Mapped[str] = mapped_column(String(20), default=QuotationSource.MANUAL, nullable=False)
    # Set when the quotation came from an AI-extracted, human-confirmed document.
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))

    supplier: Mapped[Supplier] = relationship(lazy="joined")
    items: Mapped[list["QuotationItem"]] = relationship(
        back_populates="quotation", cascade="all, delete-orphan", order_by="QuotationItem.position"
    )


class QuotationItem(IdMixin, Base):
    __tablename__ = "quotation_items"

    quotation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("quotations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    position: Mapped[int] = mapped_column(default=0, nullable=False)
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(30), default="unit", nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 4), default=Decimal("0"), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)  # qty x price
    available: Mapped[bool] = mapped_column(default=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)

    quotation: Mapped[Quotation] = relationship(back_populates="items")
