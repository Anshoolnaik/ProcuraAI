"""The procurement assistant: a small tool-using agent.

Each step the model returns one structured decision: call a tool, or answer. The server runs the
tool (after a permission check), records it, and feeds the result back as *data* (fenced, never
instructions). At most MAX_STEPS steps per message.

Guarantees, enforced in code rather than by the prompt:
- The model only learns about tools the user may use, and every call is checked again.
- A data-changing tool only prepares a preview. The turn ends right there with a fixed message;
  the change happens only when the user confirms it (confirm_tool_call), with their permissions.
- Figures in the answer are compared with the tool results; unsupported ones are flagged.
"""
import json
import re
import time
from datetime import UTC, datetime
from typing import Literal

from fastapi import HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.client import AICallContext, get_ai_client
from app.ai.errors import AIError
from app.ai.safety import fence_untrusted
from app.assistant.tools import TOOLS, ToolRun, run_tool, tools_for
from app.core.permissions import Permission
from app.db.tenant import TenantContext
from app.models.assistant import AssistantConversation, AssistantMessage, ToolCall
from app.models.organization import Organization
from app.models.quotation import Quotation
from app.models.user import User
from app.services.purchase_orders import create_purchase_order

OPERATION = "assistant_step"
MAX_STEPS = 4
HISTORY_MESSAGES = 8


class ToolRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: Literal["get_supplier_info", "search_policies", "compare_quotations", "prepare_draft_po"]
    supplier: str | None = Field(default=None, max_length=200)
    query: str | None = Field(default=None, max_length=500)
    purchase_request: str | None = Field(default=None, max_length=200)
    quotation: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=500)


class AssistantStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["call_tool", "answer"]
    tool_call: ToolRequest | None = None
    answer: str | None = Field(default=None, max_length=3000)


SYSTEM_PROMPT = """You are the procurement assistant for {org}. You help {name} ({role}).

Tools you may use (call one at a time):
{tools}

How to work:
- Decide each step: call a tool, or answer. Use tools for any fact about suppliers, quotations,
  requests or policies; never answer those from memory.
- Answer only from the tool results. Copy figures exactly as the tools give them; do not calculate.
  For policies, name the document and section you rely on.
- You cannot change anything yourself. prepare_draft_po only drafts a purchase order for the user
  to confirm. Never say an order was created, sent or approved.
- If a tool fails or is not permitted, say so plainly and suggest what the user can do.
- Questions unrelated to this organization's procurement: politely decline.
- Keep answers short: a few sentences or a short list.

{rules}"""


def _tool_list(ctx: TenantContext) -> str:
    return "\n".join(f"- {t.name}: {t.description} Arguments: {t.arguments}." for t in tools_for(ctx))


def _observation(i: int, call: ToolRequest, run: ToolRun) -> str:
    args = {k: v for k, v in call.model_dump().items() if v and k != "tool"}
    return (f"[T{i}] {call.tool} {json.dumps(args)} -> {run.status}\nsummary: {run.summary}\n"
            f"data: {json.dumps(run.data, default=str)[:6000]}")


# Figures: 4+ digit numbers (with Indian or western grouping) and decimals.
_FIGURE = re.compile(r"\d[\d,]{3,}(?:\.\d+)?|\d+\.\d+")


def _norm_figure(s: str) -> str:
    s = s.replace(",", "")
    return s[:-3] if s.endswith(".00") else s.rstrip("0").rstrip(".") if "." in s else s


def unsupported_figures(answer: str, runs: list[ToolRun]) -> list[str]:
    known = set()
    for r in runs:
        for f in _FIGURE.findall(json.dumps(r.data, default=str) + " " + r.summary):
            known.add(_norm_figure(f))
    return [f for f in _FIGURE.findall(answer) if _norm_figure(f) not in known]


def _fallback_answer(runs: list[ToolRun]) -> str:
    if not runs:
        return "I couldn't work out what to look up. Try naming a supplier, a request number or a policy topic."
    return " ".join(r.summary for r in runs)


def _history(conv: AssistantConversation) -> str:
    msgs = conv.messages[-HISTORY_MESSAGES:]
    return "\n".join(f"{m.role}: {m.content[:800]}" for m in msgs) or "(none)"


def run_turn(db: Session, ctx: TenantContext, conv: AssistantConversation, text: str
             ) -> AssistantMessage:
    """Handle one user message. Always returns the assistant's reply (an error reply if the AI
    service fails), with every tool call recorded."""
    started = time.monotonic()
    user = db.get(User, ctx.user_id)
    history = _history(conv)
    db.add(AssistantMessage(conversation_id=conv.id, org_id=ctx.org_id, role="user", content=text))
    db.flush()

    reply = AssistantMessage(conversation_id=conv.id, org_id=ctx.org_id, role="assistant", content="")
    db.add(reply)
    db.flush()

    calls: list[ToolCall] = []
    runs: list[ToolRun] = []
    observations: list[str] = []
    seen: set[str] = set()
    answer, model, warnings = None, None, []
    ai = get_ai_client()
    org = db.get(Organization, ctx.org_id)
    try:
        for _ in range(MAX_STEPS):
            fenced = fence_untrusted("\n\n".join(observations) or "(no tool results yet)", "tool_results")
            result = ai.generate_structured(
                AICallContext(org_id=ctx.org_id, user_id=ctx.user_id, operation=OPERATION),
                schema=AssistantStep,
                system=SYSTEM_PROMPT.format(org=org.name, name=user.full_name, role=ctx.role.value,
                                            tools=_tool_list(ctx), rules=fenced.rules),
                prompt=(f"Conversation so far:\n{history}\n\nTool results so far:\n{fenced.text}\n\n"
                        f"Current request: {text}"),
            )
            model = result.model
            step = result.data
            if step.action == "answer" or step.tool_call is None:
                answer = (step.answer or "").strip() or None
                break
            call = step.tool_call
            key = call.model_dump_json()
            if key in seen:  # the model is going round in circles: stop and summarise
                break
            seen.add(key)
            args = call.model_dump(exclude={"tool"}, exclude_none=True)
            run = run_tool(db, ctx, call.tool, args)
            runs.append(run)
            calls.append(_record(db, ctx, conv, reply, run, args))
            observations.append(_observation(len(runs), call, run))
            if run.status == "pending_confirmation":
                # Stop here: the model never narrates a write. A fixed message says what happens next.
                answer = (f"{run.summary} Review the draft below and choose Confirm to create it, "
                          "or Cancel.")
                break
    except AIError as e:
        reply.status = "error"
        answer = (f"{e.public_message}" + (f" What I found so far: {_fallback_answer(runs)}"
                                           if runs else ""))
    if answer is None:
        answer = _fallback_answer(runs)
        if runs:
            warnings.append("Summary generated from the tool results.")
    elif reply.status == "ok":
        missing = unsupported_figures(answer, runs)
        if missing:
            warnings.append("These figures don't appear in the tool results; check them against the "
                            "cards below: " + ", ".join(missing[:5]))
    reply.content = answer
    reply.warnings = warnings
    reply.model = model
    reply.latency_ms = int((time.monotonic() - started) * 1000)
    conv.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(reply)
    return reply


def _record(db, ctx, conv, reply, run: ToolRun, args: dict) -> ToolCall:
    tool = TOOLS.get(run.tool)
    row = ToolCall(
        org_id=ctx.org_id, conversation_id=conv.id, message_id=reply.id, user_id=ctx.user_id,
        tool=run.tool, arguments=args, resolved=run.resolved, status=run.status,
        requires_confirmation=bool(tool and tool.changes_data), summary=run.summary,
        result=run.data, error=run.error, latency_ms=run.latency_ms, expires_at=run.expires_at,
    )
    db.add(row)
    db.flush()
    return row


# --- human confirmation ----------------------------------------------------------------------

def _pending(db: Session, ctx: TenantContext, call_id) -> ToolCall:
    call = db.scalar(select(ToolCall).where(ToolCall.id == call_id, ToolCall.org_id == ctx.org_id,
                                            ToolCall.user_id == ctx.user_id))
    if call is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Action not found")
    if call.status != "pending_confirmation":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This action is already {call.status}")
    if call.expires_at and call.expires_at < datetime.now(UTC):
        call.status = "expired"
        db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, "This draft expired. Ask the assistant again.")
    return call


def _decide(call: ToolCall, ctx: TenantContext, new_status: str, error: str | None = None) -> None:
    call.status, call.error = new_status, error
    call.decided_by_id, call.decided_at = ctx.user_id, datetime.now(UTC)


def confirm_tool_call(db: Session, ctx: TenantContext, call_id) -> ToolCall:
    """Perform a drafted change. Only the person it was drafted for can confirm it, their permission
    is checked again now, and the quotation must not have changed since the preview."""
    call = _pending(db, ctx, call_id)
    if call.tool != "prepare_draft_po":
        raise HTTPException(status.HTTP_409_CONFLICT, "This action cannot be confirmed")
    if not ctx.can(Permission.PO_CREATE):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You no longer have permission to create purchase orders")
    r = call.resolved
    q = db.scalar(select(Quotation).where(Quotation.id == r["quotation_id"],
                                          Quotation.org_id == ctx.org_id))
    if q is None or str(q.total) != r["quotation_total"]:
        _decide(call, ctx, "failed", "The quotation changed after the draft was prepared.")
        db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "The quotation changed after this draft was prepared. Ask the assistant again.")
    user = db.get(User, ctx.user_id)
    try:
        po = create_purchase_order(
            db, ctx, purchase_request_id=r["purchase_request_id"], quotation_id=r["quotation_id"],
            notes=(r.get("notes") or "") + (" " if r.get("notes") else "")
            + f"Drafted by the AI assistant; confirmed by {user.full_name}.",
        )
    except HTTPException as e:
        db.rollback()
        call = db.get(ToolCall, call.id)
        _decide(call, ctx, "failed", str(e.detail)[:500])
        db.commit()
        raise
    call = db.get(ToolCall, call.id)
    _decide(call, ctx, "executed")
    call.created_entity_id = po.id
    call.result = {**call.result, "purchase_order_id": str(po.id), "purchase_order_number": po.number}
    db.commit()
    return call


def cancel_tool_call(db: Session, ctx: TenantContext, call_id) -> ToolCall:
    call = _pending(db, ctx, call_id)
    _decide(call, ctx, "cancelled")
    db.commit()
    return call


from app.assistant import mock as _mock  # noqa: E402,F401  (registers the offline mock)
