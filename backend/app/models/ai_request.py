import uuid
from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models.base import IdMixin, TimestampMixin


class AIRequest(IdMixin, TimestampMixin, Base):
    """One row per logical AI call (all its retries and any fallback included).

    Deliberately holds *metadata only*: no prompt, no document text, no model output. `input_sha256`
    and `input_chars` let us spot repeated or unusually large inputs without keeping the content."""

    __tablename__ = "ai_requests"

    org_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    workflow_run_id: Mapped[uuid.UUID | None] = mapped_column(index=True)  # linked in phase 6

    operation: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False)  # model that produced the result
    status: Mapped[str] = mapped_column(String(20), index=True, nullable=False)  # success | failed
    fallback_used: Mapped[bool] = mapped_column(default=False, nullable=False)
    attempts: Mapped[int] = mapped_column(default=1, nullable=False)

    input_tokens: Mapped[int] = mapped_column(default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(default=0, nullable=False)
    total_tokens: Mapped[int] = mapped_column(default=0, nullable=False)
    estimated_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal("0"), nullable=False
    )
    latency_ms: Mapped[int] = mapped_column(default=0, nullable=False)

    error_type: Mapped[str | None] = mapped_column(String(40))
    error_detail: Mapped[str | None] = mapped_column(String(300))  # status codes / class names only
    input_chars: Mapped[int] = mapped_column(default=0, nullable=False)
    input_sha256: Mapped[str | None] = mapped_column(String(64))
