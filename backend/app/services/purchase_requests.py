"""Purchase request lifecycle.

    draft --submit--> submitted --start_review--> under_review --approve--> approved --(PO issued)--> ordered
      ^                   |                           |  \
      |                   +--------reject-------------+---+--> rejected
      +----request_changes (with comment)-------------+
    draft/submitted --cancel--> cancelled

Every transition is declared once in TRANSITIONS with the permission it needs, so the rules are
easy to audit and impossible to bypass from an endpoint. Approval requires a prior review step,
and nobody can approve or reject their own request.
"""
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import Select
from sqlalchemy.orm import Session

from app.core.permissions import Permission
from app.db.tenant import TenantContext, scoped
from app.models.enums import EntityType, PRStatus
from app.models.purchase_request import PurchaseRequest
from app.services.common import record_event


@dataclass(frozen=True)
class Transition:
    from_states: frozenset[PRStatus]
    to_state: PRStatus
    permission: Permission
    owner_only: bool = False        # only the requester may do it
    not_owner: bool = False         # the requester may NOT do it (no self-approval)
    comment_required: bool = False


S = PRStatus
TRANSITIONS: dict[str, Transition] = {
    "submit": Transition(frozenset({S.DRAFT}), S.SUBMITTED, Permission.PR_CREATE, owner_only=True),
    "start_review": Transition(frozenset({S.SUBMITTED}), S.UNDER_REVIEW, Permission.PR_REVIEW),
    "request_changes": Transition(
        frozenset({S.SUBMITTED, S.UNDER_REVIEW}), S.DRAFT, Permission.PR_REVIEW,
        comment_required=True,
    ),
    "approve": Transition(
        frozenset({S.UNDER_REVIEW}), S.APPROVED, Permission.PR_APPROVE, not_owner=True
    ),
    "reject": Transition(
        frozenset({S.SUBMITTED, S.UNDER_REVIEW}), S.REJECTED, Permission.PR_APPROVE,
        not_owner=True, comment_required=True,
    ),
    "cancel": Transition(
        frozenset({S.DRAFT, S.SUBMITTED}), S.CANCELLED, Permission.PR_CREATE, owner_only=True
    ),
}


def visible_requests(ctx: TenantContext) -> Select[tuple[PurchaseRequest]]:
    """Employees see only their own requests; reviewers/approvers/admins see the whole org."""
    stmt = scoped(PurchaseRequest, ctx)
    if not ctx.can(Permission.PR_READ_ALL):
        stmt = stmt.where(PurchaseRequest.requester_id == ctx.user_id)
    return stmt


def get_visible_or_404(db: Session, ctx: TenantContext, pr_id) -> PurchaseRequest:
    pr = db.scalar(visible_requests(ctx).where(PurchaseRequest.id == pr_id))
    if pr is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Purchase request not found")
    return pr


def apply_transition(
    db: Session, ctx: TenantContext, pr: PurchaseRequest, action: str, comment: str | None
) -> PurchaseRequest:
    t = TRANSITIONS.get(action)
    if t is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown action '{action}'")
    if not ctx.can(t.permission):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing permission: {t.permission}")
    is_owner = pr.requester_id == ctx.user_id
    if t.owner_only and not is_owner:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the requester can do this")
    if t.not_owner and is_owner:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot decide on your own request")
    if PRStatus(pr.status) not in t.from_states:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Cannot '{action}' a request that is '{pr.status}'"
        )
    if t.comment_required and not (comment and comment.strip()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A comment is required")
    if action == "submit":
        _validate_ready_to_submit(pr)

    old = pr.status
    pr.status = t.to_state
    now = datetime.now(UTC)
    if action == "submit":
        pr.submitted_at = now
    if action in ("approve", "reject"):
        pr.decided_at = now
        pr.decided_by_id = ctx.user_id
    record_event(
        db, ctx, entity_type=EntityType.PURCHASE_REQUEST, entity_id=pr.id, action=action,
        from_status=old, to_status=t.to_state, comment=comment,
    )
    db.commit()
    return pr


def _validate_ready_to_submit(pr: PurchaseRequest) -> None:
    if not pr.items:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Add at least one item")
    if pr.estimated_budget <= 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Budget must be positive")
