import uuid

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import IdMixin, OrgScopedMixin, TimestampMixin
from app.models.user import User


class ApprovalEvent(IdMixin, TimestampMixin, OrgScopedMixin, Base):
    """Append-only audit trail of decisions and comments on any approvable entity
    (purchase request, purchase order, AI workflow). Rows are never updated or deleted."""

    __tablename__ = "approval_events"

    entity_type: Mapped[str] = mapped_column(String(30), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    action: Mapped[str] = mapped_column(String(40), nullable=False)  # submitted, approved, ...
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str | None] = mapped_column(String(30))
    comment: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)

    actor: Mapped[User] = relationship(lazy="joined")
