"""Workflow runs: start, inspect, retry/resume, cancel, and the human approval decision."""
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import DB, tenant
from app.core.permissions import Permission
from app.db.tenant import TenantContext, get_scoped_or_404
from app.models.enums import EntityType
from app.models.organization import Organization
from app.models.user import User
from app.models.workflow import WorkflowRun
from app.services.common import list_events, record_event
from app.services.purchase_requests import get_visible_or_404
from app.workflows.schemas import STAGE_LABELS, ComparisonOutput, PolicyOutput, RecommendOutput
from app.workflows.scoring import CRITERIA, normalise_weights

router = APIRouter(prefix="/workflows", tags=["workflows"])

Runner = Annotated[TenantContext, Depends(tenant(Permission.WORKFLOW_RUN))]
Approver = Annotated[TenantContext, Depends(tenant(Permission.WORKFLOW_APPROVE))]
Viewer = Annotated[TenantContext, Depends(tenant(
    Permission.WORKFLOW_RUN, Permission.WORKFLOW_APPROVE, Permission.PR_READ_ALL))]

OPEN = ("queued", "running", "waiting_review", "waiting_approval")


class StartIn(BaseModel):
    purchase_request_id: uuid.UUID
    weights: dict[str, Decimal] | None = Field(
        default=None, description="Override the organization's recommendation weights for this run.")


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "reject"]
    quotation_id: uuid.UUID | None = None  # defaults to the recommended one
    comment: str | None = Field(default=None, max_length=2000)


class StepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name: str
    label: str = ""
    status: str
    attempts: int
    output: dict | None
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    purchase_request_id: uuid.UUID
    status: str
    current_stage: str | None
    weights: dict
    executions: int
    error: str | None
    result: dict
    decision: dict | None
    created_by_id: uuid.UUID
    queued_at: datetime | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class RunDetail(RunOut):
    steps: list[StepOut]
    events: list[dict] = []


def _now():
    return datetime.now(UTC)


def _detail(db, ctx, run: WorkflowRun) -> RunDetail:
    out = RunDetail.model_validate(run)
    for s in out.steps:
        s.label = STAGE_LABELS.get(s.name, s.name)
    out.events = [{"action": e.action, "comment": e.comment, "actor": e.actor.full_name,
                   "created_at": e.created_at.isoformat()} for e in list_events(db, ctx, run.id)]
    return out


def _queue(run: WorkflowRun) -> None:
    run.status, run.queued_at, run.error = "queued", _now(), None


@router.post("", response_model=RunDetail, status_code=status.HTTP_201_CREATED)
def start_run(body: StartIn, db: DB, ctx: Runner) -> RunDetail:
    pr = get_visible_or_404(db, ctx, body.purchase_request_id)
    open_run = db.scalar(select(WorkflowRun.id).where(
        WorkflowRun.org_id == ctx.org_id, WorkflowRun.purchase_request_id == pr.id,
        WorkflowRun.status.in_(OPEN)))
    if open_run:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "An analysis is already in progress for this request")
    org = db.get(Organization, ctx.org_id)
    raw = body.weights or (org.settings or {}).get("recommendation_weights")
    try:
        weights = normalise_weights({k: str(v) for k, v in (raw or {}).items() if k in CRITERIA})
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e
    run = WorkflowRun(org_id=ctx.org_id, purchase_request_id=pr.id,
                      weights={k: str(v) for k, v in weights.items()}, created_by_id=ctx.user_id,
                      status="queued", queued_at=_now(), result={})
    db.add(run)
    db.flush()
    record_event(db, ctx, entity_type=EntityType.WORKFLOW, entity_id=run.id, action="started",
                 to_status="queued")
    db.commit()
    db.refresh(run)
    return _detail(db, ctx, run)


@router.get("", response_model=list[RunOut])
def list_runs(db: DB, ctx: Viewer, purchase_request_id: uuid.UUID | None = None) -> list[WorkflowRun]:
    stmt = select(WorkflowRun).where(WorkflowRun.org_id == ctx.org_id)
    if purchase_request_id:
        stmt = stmt.where(WorkflowRun.purchase_request_id == purchase_request_id)
    return list(db.scalars(stmt.order_by(WorkflowRun.created_at.desc()).limit(50)).unique())


@router.get("/{run_id}", response_model=RunDetail)
def get_run(run_id: uuid.UUID, db: DB, ctx: Viewer) -> RunDetail:
    return _detail(db, ctx, get_scoped_or_404(db, WorkflowRun, run_id, ctx))


@router.post("/{run_id}/resume", response_model=RunDetail)
def resume_run(run_id: uuid.UUID, db: DB, ctx: Runner) -> RunDetail:
    """Retry a failed run or continue one that waited for document review. Completed stages are
    not repeated."""
    run = get_scoped_or_404(db, WorkflowRun, run_id, ctx)
    if run.status not in ("failed", "waiting_review"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"A '{run.status}' run can't be resumed")
    action = "retried" if run.status == "failed" else "resumed"
    _queue(run)
    record_event(db, ctx, entity_type=EntityType.WORKFLOW, entity_id=run.id, action=action,
                 to_status="queued")
    db.commit()
    return _detail(db, ctx, run)


@router.post("/{run_id}/cancel", response_model=RunDetail)
def cancel_run(run_id: uuid.UUID, db: DB, ctx: Runner) -> RunDetail:
    run = get_scoped_or_404(db, WorkflowRun, run_id, ctx)
    if run.status not in ("queued", "waiting_review", "waiting_approval", "failed"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"A '{run.status}' run can't be cancelled")
    run.status, run.finished_at = "cancelled", _now()
    record_event(db, ctx, entity_type=EntityType.WORKFLOW, entity_id=run.id, action="cancelled",
                 to_status="cancelled")
    db.commit()
    return _detail(db, ctx, run)


@router.post("/{run_id}/decision", response_model=RunDetail)
def decide(run_id: uuid.UUID, body: DecisionIn, db: DB, ctx: Approver) -> RunDetail:
    """Human approval of the AI recommendation. Approving a different quotation than recommended,
    or approving despite request-level blockers, requires a justification. A quotation that failed
    eligibility or policy checks can't be approved here."""
    run = get_scoped_or_404(db, WorkflowRun, run_id, ctx)
    if run.status != "waiting_approval":
        raise HTTPException(status.HTTP_409_CONFLICT, "This run is not waiting for a decision")
    steps = {s.name: s for s in run.steps}
    rec = RecommendOutput.model_validate(steps["recommend"].output)
    comp = ComparisonOutput.model_validate(steps["compare"].output)
    pol = PolicyOutput.model_validate(steps["policy"].output)
    comment = (body.comment or "").strip() or None

    quotation_id, overridden = None, False
    if body.action == "reject":
        if not comment:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A reason is required to reject")
    else:
        quotation_id = body.quotation_id or rec.recommended_quotation_id
        if quotation_id is None:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "There is no compliant quotation to approve; reject the run instead")
        cand = next((c for c in comp.candidates if c.quotation_id == quotation_id), None)
        if cand is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "That quotation is not part of this analysis")
        if not cand.eligible or quotation_id not in set(pol.compliant_quotation_ids):
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"{cand.supplier_name}'s quotation failed eligibility or policy checks "
                                "and can't be approved")
        overridden = quotation_id != rec.recommended_quotation_id
        if (overridden or rec.blockers) and not comment:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                "Explain why: you chose a different quotation than recommended or "
                                "there are open blockers")
    user = db.get(User, ctx.user_id)
    run.decision = {"action": body.action, "quotation_id": str(quotation_id) if quotation_id else None,
                    "overridden": overridden, "decided_by_id": str(ctx.user_id),
                    "decided_by_name": user.full_name, "comment": comment,
                    "decided_at": _now().isoformat()}
    _queue(run)  # the worker continues from the approval stage
    record_event(db, ctx, entity_type=EntityType.WORKFLOW, entity_id=run.id,
                 action="recommendation_" + ("approved" if body.action == "approve" else "rejected"),
                 from_status="waiting_approval", to_status="queued",
                 comment=("Chose a different quotation than recommended. " if overridden else "")
                 + (comment or ""))
    db.commit()
    return _detail(db, ctx, run)
