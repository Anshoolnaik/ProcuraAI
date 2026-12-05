from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import DB, tenant
from app.core.permissions import Permission
from app.db.tenant import TenantContext
from app.services.dashboard import compute_dashboard

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("")
def dashboard(
    db: DB, ctx: Annotated[TenantContext, Depends(tenant(Permission.DASHBOARD_READ))]
) -> dict:
    return compute_dashboard(db, ctx)
