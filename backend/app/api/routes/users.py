"""User management.

Org Admins manage users in their own organization only. Super Admins manage users platform-wide
(mainly to create each organization's first admin). Nobody except a Super Admin can create or
promote a Super Admin.
"""
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select

from app.api.deps import DB, require
from app.core.permissions import Permission, Role
from app.core.security import hash_password
from app.models.organization import Organization
from app.models.user import User
from app.schemas.admin import UserCreate, UserUpdate
from app.schemas.auth import UserOut

router = APIRouter(prefix="/users", tags=["users"])

UserManager = Annotated[User, Depends(require(Permission.USER_MANAGE))]


def _is_super(user: User) -> bool:
    return user.role == Role.SUPER_ADMIN


def _get_manageable_user(db: DB, actor: User, user_id: uuid.UUID) -> User:
    target = db.get(User, user_id)
    if target is None or (not _is_super(actor) and target.org_id != actor.org_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return target


@router.get("", response_model=list[UserOut])
def list_users(db: DB, actor: UserManager, org_id: uuid.UUID | None = None) -> list[User]:
    stmt = select(User).order_by(User.full_name)
    if _is_super(actor):
        if org_id is not None:
            stmt = stmt.where(User.org_id == org_id)
    else:
        stmt = stmt.where(User.org_id == actor.org_id)  # query param ignored for org admins
    return list(db.scalars(stmt))


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, db: DB, actor: UserManager) -> User:
    if body.role == Role.SUPER_ADMIN and not _is_super(actor):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cannot create a Super Admin")

    if _is_super(actor):
        org_id = None if body.role == Role.SUPER_ADMIN else body.org_id
        if body.role != Role.SUPER_ADMIN:
            if org_id is None or db.get(Organization, org_id) is None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Valid org_id required")
    else:
        org_id = actor.org_id

    if db.scalar(select(User).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")

    user = User(
        org_id=org_id,
        email=body.email.lower(),
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role=body.role,
        department=body.department,
    )
    db.add(user)
    db.commit()
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: uuid.UUID, body: UserUpdate, db: DB, actor: UserManager) -> User:
    target = _get_manageable_user(db, actor, user_id)
    changes = body.model_dump(exclude_unset=True)

    if changes.get("role") == Role.SUPER_ADMIN and not _is_super(actor):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cannot grant Super Admin")
    if target.id == actor.id and ("role" in changes or changes.get("is_active") is False):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot change your own role or status")

    password = changes.pop("password", None)
    if password:
        target.password_hash = hash_password(password)
    for field, value in changes.items():
        setattr(target, field, value)
    db.commit()
    return target
