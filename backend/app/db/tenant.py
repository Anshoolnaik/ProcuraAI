"""Tenant isolation helpers.

Every query against an org-scoped table is built through `scoped()` / `get_scoped_or_404()`, so the
org filter is applied in one place rather than remembered in every endpoint. A record from another
organization is reported as 404 (not 403) so the API does not reveal that it exists.
"""
import uuid
from dataclasses import dataclass
from typing import TypeVar

from fastapi import HTTPException, status
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.core.permissions import Permission, Role, has_permission

T = TypeVar("T")


@dataclass(frozen=True)
class TenantContext:
    """Who is acting and in which organization. Derived from the authenticated user's DB record,
    never from request bodies or headers."""

    user_id: uuid.UUID
    org_id: uuid.UUID
    role: Role

    def can(self, permission: Permission) -> bool:
        return has_permission(self.role, permission)


def scoped(model: type[T], ctx: TenantContext) -> Select[tuple[T]]:
    return select(model).where(model.org_id == ctx.org_id)  # type: ignore[attr-defined]


def get_scoped_or_404(db: Session, model: type[T], obj_id: uuid.UUID, ctx: TenantContext) -> T:
    obj = db.scalar(scoped(model, ctx).where(model.id == obj_id))  # type: ignore[attr-defined]
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__name__} not found")
    return obj
