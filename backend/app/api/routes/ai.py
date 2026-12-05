from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.ai.client import AICallContext, get_ai_client
from app.api.deps import DB, tenant
from app.core.permissions import Permission
from app.db.tenant import TenantContext
from app.services.ai_usage import usage_summary

router = APIRouter(prefix="/ai", tags=["ai"])

UsageReader = Annotated[TenantContext, Depends(tenant(Permission.AI_USAGE_READ))]


@router.get("/usage")
def ai_usage(db: DB, ctx: UsageReader, days: Annotated[int, Query(ge=1, le=365)] = 30) -> dict:
    return usage_summary(db, ctx, days)


class HealthCheckOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ok"]
    message: str = Field(max_length=200)


@router.post("/health-check")
def ai_health_check(ctx: UsageReader) -> dict:
    """Makes one small structured call through the full pipeline (rate limit, retries, fallback,
    schema validation, usage recording) and reports how it went."""
    result = get_ai_client().generate_structured(
        AICallContext(org_id=ctx.org_id, user_id=ctx.user_id, operation="health_check"),
        schema=HealthCheckOutput,
        system="You are a connectivity check. Reply with status 'ok' and a one-sentence message.",
        prompt="Confirm you can produce structured JSON output.",
        thinking="minimal",
    )
    return {
        "output": result.data.model_dump(),
        "model": result.model,
        "fallback_used": result.fallback_used,
        "attempts": result.attempts,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "latency_ms": result.latency_ms,
        "request_id": result.request_id,
    }
