import secrets

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from app.api.deps import DB, CurrentUser
from app.core.permissions import ROLE_PERMISSIONS, Role
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.schemas.auth import LoginRequest, MeOut, TokenResponse, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])

# Checked against when the email is unknown, so unknown emails take as long as wrong passwords
# (avoids leaking which emails exist through response timing).
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: DB) -> TokenResponse:
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    password_ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not password_ok or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    if user.organization is not None and not user.organization.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    return TokenResponse(access_token=create_access_token(user.id))


@router.get("/me", response_model=MeOut)
def me(user: CurrentUser) -> MeOut:
    base = UserOut.model_validate(user).model_dump()
    return MeOut(
        **base,
        organization=user.organization,
        permissions=sorted(ROLE_PERMISSIONS[Role(user.role)]),
    )
