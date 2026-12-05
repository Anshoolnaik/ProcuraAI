"""Procurement assistant: conversations, tool calls, and confirming drafted changes."""
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import DB, tenant
from app.assistant.agent import cancel_tool_call, confirm_tool_call, run_turn
from app.assistant.tools import tools_for
from app.core.permissions import Permission
from app.db.tenant import TenantContext
from app.models.assistant import AssistantConversation, ToolCall

router = APIRouter(prefix="/assistant", tags=["assistant"])

# Every tenant role can chat; what the assistant can do for them depends on their permissions.
User = Annotated[TenantContext, Depends(tenant(Permission.SUPPLIER_READ, Permission.KB_QUERY))]


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=2000)


class ToolOut(BaseModel):
    name: str
    label: str
    description: str
    changes_data: bool


class ToolCallOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tool: str
    arguments: dict
    status: str
    requires_confirmation: bool
    summary: str
    result: dict
    error: str | None
    latency_ms: int
    expires_at: datetime | None
    decided_at: datetime | None
    created_entity_id: uuid.UUID | None
    created_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    role: str
    content: str
    status: str
    warnings: list[str]
    model: str | None
    latency_ms: int | None
    created_at: datetime
    tool_calls: list[ToolCallOut]


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


def _mine(db, ctx: TenantContext, conv_id: uuid.UUID) -> AssistantConversation:
    conv = db.scalar(select(AssistantConversation).where(
        AssistantConversation.id == conv_id, AssistantConversation.org_id == ctx.org_id,
        AssistantConversation.user_id == ctx.user_id))
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return conv


def _detail(db, conv: AssistantConversation) -> ConversationDetail:
    db.expire(conv)
    return ConversationDetail.model_validate(conv)


@router.get("/tools", response_model=list[ToolOut])
def my_tools(ctx: User) -> list[ToolOut]:
    """The tools the assistant can use for the current user."""
    return [ToolOut(name=t.name, label=t.label, description=t.description,
                    changes_data=t.changes_data) for t in tools_for(ctx)]


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(db: DB, ctx: User) -> list[AssistantConversation]:
    return list(db.scalars(select(AssistantConversation).where(
        AssistantConversation.org_id == ctx.org_id, AssistantConversation.user_id == ctx.user_id)
        .order_by(AssistantConversation.updated_at.desc()).limit(50)))


@router.post("/conversations", response_model=ConversationDetail, status_code=201)
def start_conversation(body: MessageIn, db: DB, ctx: User) -> ConversationDetail:
    title = body.message.strip().splitlines()[0][:120]
    conv = AssistantConversation(org_id=ctx.org_id, user_id=ctx.user_id, title=title)
    db.add(conv)
    db.flush()
    run_turn(db, ctx, conv, body.message.strip())
    return _detail(db, conv)


@router.get("/conversations/{conv_id}", response_model=ConversationDetail)
def get_conversation(conv_id: uuid.UUID, db: DB, ctx: User) -> ConversationDetail:
    return _detail(db, _mine(db, ctx, conv_id))


@router.post("/conversations/{conv_id}/messages", response_model=ConversationDetail)
def send_message(conv_id: uuid.UUID, body: MessageIn, db: DB, ctx: User) -> ConversationDetail:
    conv = _mine(db, ctx, conv_id)
    run_turn(db, ctx, conv, body.message.strip())
    return _detail(db, conv)


@router.delete("/conversations/{conv_id}", status_code=204)
def delete_conversation(conv_id: uuid.UUID, db: DB, ctx: User) -> None:
    db.delete(_mine(db, ctx, conv_id))
    db.commit()


@router.post("/tool-calls/{call_id}/confirm", response_model=ToolCallOut)
def confirm(call_id: uuid.UUID, db: DB, ctx: User) -> ToolCall:
    """The human confirmation step: only here does a drafted change actually happen."""
    return confirm_tool_call(db, ctx, call_id)


@router.post("/tool-calls/{call_id}/cancel", response_model=ToolCallOut)
def cancel(call_id: uuid.UUID, db: DB, ctx: User) -> ToolCall:
    return cancel_tool_call(db, ctx, call_id)


@router.get("/tool-calls", response_model=list[ToolCallOut])
def audit(db: DB, ctx: Annotated[TenantContext, Depends(tenant(Permission.AI_USAGE_READ))],
          limit: int = 100) -> list[ToolCall]:
    """Audit trail of tool use across the organization (admins and procurement managers)."""
    return list(db.scalars(select(ToolCall).where(ToolCall.org_id == ctx.org_id)
                           .order_by(ToolCall.created_at.desc()).limit(min(limit, 500))))
