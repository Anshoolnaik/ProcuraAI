import uuid
from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import IdMixin, OrgScopedMixin, TimestampMixin
from app.models.enums import SupplierStatus


class Supplier(IdMixin, TimestampMixin, OrgScopedMixin, Base):
    __tablename__ = "suppliers"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    contact_name: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(Text)
    tax_id: Mapped[str | None] = mapped_column(String(50))
    categories: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    payment_terms: Mapped[str | None] = mapped_column(String(100))     # e.g. "Net 30"
    payment_terms_days: Mapped[int | None] = mapped_column()           # e.g. 30
    status: Mapped[str] = mapped_column(String(20), default=SupplierStatus.ACTIVE, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)

    # Performance. rating is a human score (0-5); delivery metrics are recomputed from delivered
    # purchase orders (services/suppliers.py) and seeded with history for demo data.
    rating: Mapped[Decimal] = mapped_column(Numeric(3, 2), default=Decimal("3.00"), nullable=False)
    on_time_delivery_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), default=Decimal("1.0000"), nullable=False
    )
    avg_delivery_delay_days: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), default=Decimal("0"), nullable=False
    )
    completed_orders: Mapped[int] = mapped_column(default=0, nullable=False)

    products: Mapped[list["SupplierProduct"]] = relationship(
        back_populates="supplier", cascade="all, delete-orphan", order_by="SupplierProduct.name"
    )


class SupplierProduct(IdMixin, Base):
    __tablename__ = "supplier_products"

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("suppliers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    sku: Mapped[str | None] = mapped_column(String(80))
    category: Mapped[str | None] = mapped_column(String(100))
    unit: Mapped[str] = mapped_column(String(30), default="unit", nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    lead_time_days: Mapped[int | None] = mapped_column()
    in_stock: Mapped[bool] = mapped_column(default=True, nullable=False)

    supplier: Mapped[Supplier] = relationship(back_populates="products")
