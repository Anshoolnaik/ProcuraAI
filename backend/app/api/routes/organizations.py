"""Platform-level organization management (Super Admin only)."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import DB, require
from app.core.permissions import Permission
from app.models.ai_request import AIRequest
from app.models.organization import Organization
from app.models.purchase_order import PurchaseOrder
from app.models.purchase_request import PurchaseRequest
from app.models.user import User
from app.schemas.admin import OrganizationCreate, OrganizationUpdate
from app.schemas.auth import OrganizationOut

router = APIRouter(prefix="/organizations", tags=["organizations"])

SuperAdmin = Annotated[User, Depends(require(Permission.ORG_MANAGE))]
PlatformViewer = Annotated[User, Depends(require(Permission.PLATFORM_METRICS))]


class OrganizationMetrics(BaseModel):
    """Counts only: the platform operator sees how much each tenant uses, never what is in it."""
    org_id: uuid.UUID
    users: int
    active_users: int
    purchase_requests: int
    purchase_orders: int
    ai_requests: int
    ai_failed: int
    ai_tokens: int
    ai_cost_usd: str


@router.get("", response_model=list[OrganizationOut])
def list_organizations(db: DB, _: SuperAdmin) -> list[Organization]:
    return list(db.scalars(select(Organization).order_by(Organization.name)))


@router.post("", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED)
def create_organization(body: OrganizationCreate, db: DB, _: SuperAdmin) -> Organization:
    if db.scalar(select(Organization).where(Organization.slug == body.slug)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Slug already in use")
    org = Organization(**body.model_dump())
    db.add(org)
    db.commit()
    return org


@router.patch("/{org_id}", response_model=OrganizationOut)
def update_organization(org_id: uuid.UUID, body: OrganizationUpdate, db: DB, _: SuperAdmin) -> Organization:
    """Deactivating an organization signs out all of its users at their next request."""
    org = db.get(Organization, org_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(org, field, value)
    db.commit()
    return org


@router.get("/metrics", response_model=list[OrganizationMetrics])
def organization_metrics(db: DB, _: PlatformViewer) -> list[OrganizationMetrics]:
    def by_org(*cols, model, where=None):
        stmt = select(model.org_id, *cols).group_by(model.org_id)
        if where is not None:
            stmt = stmt.where(where)
        return {row[0]: row[1:] for row in db.execute(stmt)}

    users = by_org(func.count(), func.count().filter(User.is_active), model=User,
                   where=User.org_id.is_not(None))
    prs = by_org(func.count(), model=PurchaseRequest)
    pos = by_org(func.count(), model=PurchaseOrder)
    ai = by_org(func.count(), func.count().filter(AIRequest.status == "failed"),
                func.coalesce(func.sum(AIRequest.total_tokens), 0),
                func.coalesce(func.sum(AIRequest.estimated_cost_usd), 0), model=AIRequest,
                where=AIRequest.org_id.is_not(None))
    out = []
    for org_id in db.scalars(select(Organization.id).order_by(Organization.name)):
        u, a = users.get(org_id, (0, 0)), ai.get(org_id, (0, 0, 0, 0))
        out.append(OrganizationMetrics(
            org_id=org_id, users=u[0], active_users=u[1],
            purchase_requests=prs.get(org_id, (0,))[0], purchase_orders=pos.get(org_id, (0,))[0],
            ai_requests=a[0], ai_failed=a[1], ai_tokens=int(a[2]), ai_cost_usd=str(a[3])))
    return out
