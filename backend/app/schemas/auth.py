import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.permissions import Permission, Role


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    currency: str
    is_active: bool


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: Role
    department: str | None
    is_active: bool
    org_id: uuid.UUID | None


class MeOut(UserOut):
    organization: OrganizationOut | None
    permissions: list[Permission]
