"""Small shared helpers: human-readable document numbers and the audit trail."""
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.tenant import TenantContext
from app.models.approval import ApprovalEvent
from app.models.organization import Organization


def next_number(db: Session, model, ctx: TenantContext, prefix: str) -> str:
    """Next per-organization sequence like PR-2026-0007.

    The organization row is locked (SELECT ... FOR UPDATE) for the rest of the transaction, so two
    concurrent requests in the same org cannot get the same number. Different orgs don't block
    each other. The unique (org_id, number) constraint is the final safety net."""
    db.execute(select(Organization.id).where(Organization.id == ctx.org_id).with_for_update())
    year_prefix = f"{prefix}-{datetime.now(UTC).year}-"
    last = db.scalar(
        select(func.max(model.number)).where(
            model.org_id == ctx.org_id, model.number.like(f"{year_prefix}%")
        )
    )
    seq = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{year_prefix}{seq:04d}"


def record_event(
    db: Session,
    ctx: TenantContext,
    *,
    entity_type: str,
    entity_id: uuid.UUID,
    action: str,
    from_status: str | None = None,
    to_status: str | None = None,
    comment: str | None = None,
) -> ApprovalEvent:
    event = ApprovalEvent(
        org_id=ctx.org_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        from_status=from_status,
        to_status=to_status,
        comment=comment,
        actor_id=ctx.user_id,
    )
    db.add(event)
    return event


def list_events(db: Session, ctx: TenantContext, entity_id: uuid.UUID) -> list[ApprovalEvent]:
    return list(
        db.scalars(
            select(ApprovalEvent)
            .where(ApprovalEvent.org_id == ctx.org_id, ApprovalEvent.entity_id == entity_id)
            .order_by(ApprovalEvent.created_at, ApprovalEvent.id)
        )
    )
