import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import IdMixin, OrgScopedMixin, TimestampMixin
from app.models.enums import Priority, PRStatus
from app.models.user import User


class PurchaseRequest(IdMixin, TimestampMixin, OrgScopedMixin, Base):
    __tablename__ = "purchase_requests"
    __table_args__ = (UniqueConstraint("org_id", "number"),)

    number: Mapped[str] = mapped_column(String(30), nullable=False)  # PR-2026-0001, per org
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    department: Mapped[str] = mapped_column(String(100), nullable=False)
    priority: Mapped[str] = mapped_column(String(10), default=Priority.MEDIUM, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default=PRStatus.DRAFT, index=True, nullable=False
    )
    estimated_budget: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="INR", nullable=False)
    expected_delivery_date: Mapped[date | None] = mapped_column(Date)

    requester_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    requester: Mapped[User] = relationship(foreign_keys=[requester_id], lazy="joined")
    items: Mapped[list["PurchaseRequestItem"]] = relationship(
        back_populates="purchase_request", cascade="all, delete-orphan",
        order_by="PurchaseRequestItem.position",
    )


class PurchaseRequestItem(IdMixin, Base):
    __tablename__ = "purchase_request_items"

    purchase_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("purchase_requests.id", ondelete="CASCADE"), index=True, nullable=False
    )
    position: Mapped[int] = mapped_column(default=0, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(30), default="unit", nullable=False)
    estimated_unit_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))

    purchase_request: Mapped[PurchaseRequest] = relationship(back_populates="items")
