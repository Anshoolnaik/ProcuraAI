import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select

from app.api.deps import DB, tenant
from app.core.permissions import Permission
from app.db.tenant import TenantContext
from app.models.enums import Priority, PRStatus
from app.models.purchase_request import PurchaseRequest, PurchaseRequestItem
from app.schemas.procurement import (
    Page, PRCreate, PRDetail, PROut, PRTransitionIn, PRUpdate,
)
from app.services import purchase_requests as svc
from app.services.common import list_events, next_number

router = APIRouter(prefix="/purchase-requests", tags=["purchase requests"])

# Anyone who can see requests at all (own or all); visibility is narrowed in svc.visible_requests.
Viewer = Annotated[
    TenantContext, Depends(tenant(Permission.PR_READ_OWN, Permission.PR_READ_ALL))
]
Creator = Annotated[TenantContext, Depends(tenant(Permission.PR_CREATE))]


def _items(items) -> list[PurchaseRequestItem]:
    return [PurchaseRequestItem(position=i, **item.model_dump()) for i, item in enumerate(items)]


def _detail(db, ctx: TenantContext, pr: PurchaseRequest) -> PRDetail:
    out = PRDetail.model_validate(pr)
    out.events = list_events(db, ctx, pr.id)
    out.allowed_actions = allowed_actions(ctx, pr)
    return out


def allowed_actions(ctx: TenantContext, pr: PurchaseRequest) -> list[str]:
    """What the current user may do next; the UI uses this to show buttons. The server still
    re-checks every rule when the action is posted."""
    is_owner = pr.requester_id == ctx.user_id
    return [
        name for name, t in svc.TRANSITIONS.items()
        if PRStatus(pr.status) in t.from_states and ctx.can(t.permission)
        and not (t.owner_only and not is_owner) and not (t.not_owner and is_owner)
    ]


@router.get("", response_model=Page[PROut])
def list_requests(
    db: DB,
    ctx: Viewer,
    status_: Annotated[list[PRStatus] | None, Query(alias="status")] = None,
    department: Annotated[str | None, Query(max_length=100)] = None,
    priority: Priority | None = None,
    mine: bool = False,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    stmt = svc.visible_requests(ctx)
    if status_:
        stmt = stmt.where(PurchaseRequest.status.in_(status_))
    if department:
        stmt = stmt.where(PurchaseRequest.department == department)
    if priority:
        stmt = stmt.where(PurchaseRequest.priority == priority)
    if mine:
        stmt = stmt.where(PurchaseRequest.requester_id == ctx.user_id)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(PurchaseRequest.title.ilike(like), PurchaseRequest.number.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(PurchaseRequest.created_at.desc(), PurchaseRequest.id).limit(limit).offset(offset)
    ).all()
    return {"items": items, "total": total}


@router.post("", response_model=PRDetail, status_code=status.HTTP_201_CREATED)
def create_request(body: PRCreate, db: DB, ctx: Creator) -> PRDetail:
    pr = PurchaseRequest(
        org_id=ctx.org_id,
        number=next_number(db, PurchaseRequest, ctx, "PR"),
        requester_id=ctx.user_id,
        status=PRStatus.DRAFT,
        **body.model_dump(exclude={"items"}),
    )
    pr.items = _items(body.items)
    db.add(pr)
    db.commit()
    return _detail(db, ctx, pr)


@router.get("/{pr_id}", response_model=PRDetail)
def get_request(pr_id: uuid.UUID, db: DB, ctx: Viewer) -> PRDetail:
    return _detail(db, ctx, svc.get_visible_or_404(db, ctx, pr_id))


@router.patch("/{pr_id}", response_model=PRDetail)
def update_request(pr_id: uuid.UUID, body: PRUpdate, db: DB, ctx: Creator) -> PRDetail:
    pr = svc.get_visible_or_404(db, ctx, pr_id)
    if pr.requester_id != ctx.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the requester can edit")
    if pr.status != PRStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only drafts can be edited")
    for field, value in body.model_dump(exclude_unset=True, exclude={"items"}).items():
        setattr(pr, field, value)
    if body.items is not None:
        pr.items = _items(body.items)
    db.commit()
    return _detail(db, ctx, pr)


@router.post("/{pr_id}/transitions", response_model=PRDetail)
def transition_request(pr_id: uuid.UUID, body: PRTransitionIn, db: DB, ctx: Viewer) -> PRDetail:
    pr = svc.get_visible_or_404(db, ctx, pr_id)
    svc.apply_transition(db, ctx, pr, body.action, body.comment)
    return _detail(db, ctx, pr)
