import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import IdMixin, OrgScopedMixin, TimestampMixin
from app.models.user import User


class WorkflowRun(IdMixin, TimestampMixin, OrgScopedMixin, Base):
    """One AI procurement analysis of a purchase request.

    status: queued -> running -> (waiting_review | waiting_approval | completed | failed)
            waiting_* -> queued (resume)  ·  failed -> queued (retry)  ·  any open -> cancelled
    `decision` holds the human approval (who, which quotation, comment). The run never acts on
    a recommendation without it."""

    __tablename__ = "workflow_runs"

    purchase_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("purchase_requests.id", ondelete="CASCADE"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    current_stage: Mapped[str | None] = mapped_column(String(40))
    weights: Mapped[dict] = mapped_column(JSONB, nullable=False)  # snapshot used for scoring
    executions: Mapped[int] = mapped_column(default=0, nullable=False)  # times picked up
    error: Mapped[str | None] = mapped_column(String(500))
    result: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    decision: Mapped[dict | None] = mapped_column(JSONB)
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_by: Mapped[User] = relationship(lazy="joined")
    steps: Mapped[list["WorkflowStep"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="WorkflowStep.position"
    )


class WorkflowStep(IdMixin, TimestampMixin, Base):
    """A stage of a run with its validated output. A stage that succeeded is never executed again
    for the same run: on resume or retry its stored output is reused."""

    __tablename__ = "workflow_steps"
    __table_args__ = (UniqueConstraint("run_id", "name"),)

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workflow_runs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    position: Mapped[int] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # pending|running|succeeded|failed|waiting|skipped
    attempts: Mapped[int] = mapped_column(default=0, nullable=False)
    output: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column()

    run: Mapped[WorkflowRun] = relationship(back_populates="steps")
