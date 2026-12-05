"""Platform-level organization management (Super Admin only)."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import DB, require
from app.core.permissions import Permission
from app.models.organization import Organization
from app.models.user import User
from app.schemas.admin import OrganizationCreate
from app.schemas.auth import OrganizationOut

router = APIRouter(prefix="/organizations", tags=["organizations"])

SuperAdmin = Annotated[User, Depends(require(Permission.ORG_MANAGE))]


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
