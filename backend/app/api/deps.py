"""FastAPI dependencies for authentication, permissions and tenant context."""
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.permissions import Permission, Role, has_permission
from app.core.security import decode_access_token
from app.db.session import get_db
from app.db.tenant import TenantContext
from app.models.user import User

bearer = HTTPBearer(auto_error=False)

DB = Annotated[Session, Depends(get_db)]


def get_current_user(
    db: DB, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> User:
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED, "Not authenticated", headers={"WWW-Authenticate": "Bearer"}
    )
    if creds is None:
        raise unauthorized
    user_id = decode_access_token(creds.credentials)
    if user_id is None:
        raise unauthorized
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    if user.organization is not None and not user.organization.is_active:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require(permission: Permission):
    """Dependency factory: the caller must hold `permission`. Returns the user."""

    def checker(user: CurrentUser) -> User:
        if not has_permission(user.role, permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing permission: {permission}")
        return user

    return checker


def tenant(*permissions: Permission):
    """Dependency factory for tenant endpoints: the user must hold at least one of `permissions`
    (e.g. pr:read_own OR pr:read_all); returns a TenantContext. Users without an organization
    (Super Admin) cannot access tenant data at all."""

    def checker(user: CurrentUser) -> TenantContext:
        if not any(has_permission(user.role, p) for p in permissions):
            needed = " or ".join(permissions)
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing permission: {needed}")
        if user.org_id is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Tenant data requires an organization")
        return TenantContext(user_id=user.id, org_id=user.org_id, role=Role(user.role))

    return checker
