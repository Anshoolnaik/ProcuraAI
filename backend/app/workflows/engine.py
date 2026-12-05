"""Procurement analysis workflow, orchestrated with LangGraph.

    validate -> extract --(documents need human review?)--> pause: waiting_review
                    \\-> compare  \\   (run in parallel)
                    \\-> policy   /-> recommend -> approval --(no decision yet)--> pause: waiting_approval
                                                     \\-> finalize (prepare the purchase order)

Persistence and resumption: every stage is wrapped by `stage()`, which records status, attempts,
timing, errors and the validated output in workflow_steps. When a run is executed again (after a
failure, after human review, after approval) the graph starts from the top, but each stage that
already succeeded returns its stored output instead of running: completed AI work is never
repeated. Parallel stages use separate database sessions (LangGraph runs them on threads).
"""
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any, TypedDict

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.policy_review import review_terms
from app.agents.recommendation import OPERATION as RECOMMEND_OP, explain
from app.ai.client import AICallContext
from app.ai.errors import AIError
from app.core.permissions import Role
from app.db.session import SessionLocal
from app.db.tenant import TenantContext
from app.models.document import Document, Extraction
from app.models.enums import DocumentKind, ExtractionStatus, PRStatus, QuotationStatus
from app.models.organization import Organization
from app.models.purchase_request import PurchaseRequest
from app.models.quotation import Quotation
from app.models.workflow import WorkflowRun, WorkflowStep
from app.services.extractions import extract_document
from app.services.knowledge import search_batch
from app.services.pricing import money, savings_against
from app.services.purchase_orders import create_purchase_order
from app.workflows import policy_rules
from app.workflows.schemas import (
    STAGE_LABELS, STAGE_MODELS, STAGES, ApprovalOutput, ComparisonOutput, ExtractedDocument,
    ExtractOutput, FinalizeOutput, PolicyOutput, RecommendOutput, ValidateOutput,
)
from app.workflows.scoring import Candidate, normalise_weights, score_candidates

log = logging.getLogger("procura.workflow")

QUOTABLE = {PRStatus.SUBMITTED, PRStatus.UNDER_REVIEW, PRStatus.APPROVED}


class WorkflowError(Exception):
    """A business reason the stage cannot continue; shown to users as is."""


class StageFailed(Exception):
    def __init__(self, stage: str, message: str):
        super().__init__(message)
        self.stage, self.message = stage, message


@dataclass
class Pause:
    status: str  # waiting_review | waiting_approval
    output: dict | None = None


@dataclass
class RunCtx:
    db: Session
    run: WorkflowRun
    outputs: dict[str, BaseModel]

    @property
    def tenant(self) -> TenantContext:
        return TenantContext(user_id=self.run.created_by_id, org_id=self.run.org_id,
                             role=Role(self.run.created_by.role))

    def ai(self, operation: str) -> AICallContext:
        return AICallContext(org_id=self.run.org_id, user_id=self.run.created_by_id,
                             operation=operation, workflow_run_id=self.run.id)

    @property
    def pr(self) -> PurchaseRequest:
        return self.db.get(PurchaseRequest, self.run.purchase_request_id)


def _merge(a: dict, b: dict) -> dict:
    return {**(a or {}), **(b or {})}


class State(TypedDict, total=False):
    run_id: str
    outputs: Annotated[dict, _merge]  # stage name -> stored (JSON) output
    stop: str | None


def _now() -> datetime:
    return datetime.now(UTC)


def public_error(e: Exception) -> str:
    if isinstance(e, WorkflowError):
        return str(e)
    if isinstance(e, AIError):
        return f"{e.public_message} ({e.error_type})"
    if isinstance(e, HTTPException):
        return str(e.detail)
    return f"Unexpected error ({type(e).__name__}). The failure was logged; retry the run."


def stage(name: str, fn):
    model = STAGE_MODELS[name]

    def node(state: State) -> dict:
        run_id = uuid.UUID(state["run_id"])
        with SessionLocal() as db:
            run = db.get(WorkflowRun, run_id)
            step = db.scalar(select(WorkflowStep).where(WorkflowStep.run_id == run_id,
                                                        WorkflowStep.name == name))
            if step.status == "succeeded":
                model.model_validate(step.output)  # stored outputs are re-validated before reuse
                return {"outputs": {name: step.output}}

            started = _now()
            step.status, step.attempts, step.error = "running", step.attempts + 1, None
            step.started_at, step.finished_at = started, None
            run.current_stage, run.heartbeat_at = name, started
            db.commit()
            t0 = time.monotonic()
            outputs = {k: STAGE_MODELS[k].model_validate(v)
                       for k, v in (state.get("outputs") or {}).items()}
            try:
                result = fn(RunCtx(db, run, outputs))
                if not isinstance(result, Pause):
                    result = model.model_validate(result)
            except Exception as e:  # noqa: BLE001 - every failure is recorded on the step
                db.rollback()
                message = public_error(e)
                if not isinstance(e, (WorkflowError, AIError)):
                    log.exception("workflow stage %s failed run=%s", name, run_id)
                step = db.get(WorkflowStep, step.id)
                step.status, step.error = "failed", message
                step.finished_at = _now()
                step.duration_ms = int((time.monotonic() - t0) * 1000)
                db.commit()
                raise StageFailed(name, message) from e

            step = db.get(WorkflowStep, step.id)
            run = db.get(WorkflowRun, run_id)
            step.finished_at = _now()
            step.duration_ms = int((time.monotonic() - t0) * 1000)
            if isinstance(result, Pause):
                step.status, step.output = "waiting", result.output
                run.status = result.status
                db.commit()
                log.info("workflow run=%s paused at %s (%s)", run_id, name, result.status)
                return {"stop": result.status}
            step.status, step.output = "succeeded", result.model_dump(mode="json")
            db.commit()
            log.info("workflow run=%s stage=%s succeeded in %d ms", run_id, name, step.duration_ms)
            return {"outputs": {name: step.output}}

    return node


# --- stages ---------------------------------------------------------------------------------

def _open_quotations(db: Session, pr: PurchaseRequest) -> list[Quotation]:
    return list(db.scalars(select(Quotation).where(
        Quotation.org_id == pr.org_id, Quotation.purchase_request_id == pr.id,
        Quotation.status == QuotationStatus.RECEIVED,
    ).order_by(Quotation.created_at)).unique())


def _quotation_documents(db: Session, pr: PurchaseRequest) -> list[Document]:
    return list(db.scalars(select(Document).where(
        Document.org_id == pr.org_id, Document.purchase_request_id == pr.id,
        Document.kind == DocumentKind.QUOTATION,
    ).order_by(Document.created_at)).unique())


def _injection_flags(db: Session, quotations: list[Quotation]) -> dict:
    flags = {}
    for q in quotations:
        flagged = False
        if q.document_id:
            doc = db.get(Document, q.document_id)
            ex = db.scalar(select(Extraction).where(Extraction.quotation_id == q.id))
            flagged = bool(doc and doc.injection_findings) or bool(
                ex and ex.data and ex.data.get("embedded_instructions"))
        flags[q.id] = flagged
    return flags


def validate_stage(c: RunCtx) -> ValidateOutput:
    pr = c.pr
    if PRStatus(pr.status) not in QUOTABLE:
        raise WorkflowError(f"The request is '{pr.status}'. Analysis needs a submitted, "
                            "under-review or approved request.")
    quotes, docs = _open_quotations(c.db, pr), _quotation_documents(c.db, pr)
    if not quotes and not docs:
        raise WorkflowError("No quotations or quotation documents are attached to this request yet.")
    return ValidateOutput(
        purchase_request_number=pr.number, estimated_budget=str(pr.estimated_budget),
        currency=pr.currency, priority=pr.priority,
        needed_by=pr.expected_delivery_date.isoformat() if pr.expected_delivery_date else None,
        quotation_ids=[q.id for q in quotes], quotation_document_ids=[d.id for d in docs],
    )


def extract_stage(c: RunCtx):
    """Reads every quotation document that hasn't been read yet. Extractions wait for a person to
    check them (human-in-the-loop correction); the run pauses until all are confirmed or rejected."""
    docs, new = [], 0
    for doc in _quotation_documents(c.db, c.pr):
        ex = c.db.scalar(select(Extraction).where(Extraction.document_id == doc.id)
                         .order_by(Extraction.created_at.desc()))
        if ex is None or ex.status == ExtractionStatus.FAILED:
            ex = extract_document(c.db, c.tenant, doc, c.ai("document_extraction"))
            new += 1
            if ex.status == ExtractionStatus.FAILED:
                raise WorkflowError(f"Could not read “{doc.title}”: {ex.error}")
        docs.append(ExtractedDocument(document_id=doc.id, title=doc.title, extraction_id=ex.id,
                                      status=ex.status,
                                      injection_flagged=bool(doc.injection_findings)))
    awaiting = [d.extraction_id for d in docs if d.status == ExtractionStatus.NEEDS_REVIEW]
    out = ExtractOutput(documents=docs, awaiting_review=awaiting, newly_extracted=new)
    if awaiting:
        return Pause("waiting_review", out.model_dump(mode="json"))
    if not _open_quotations(c.db, c.pr):
        raise WorkflowError("No quotations to compare: every extracted document was rejected.")
    return out


def compare_stage(c: RunCtx) -> ComparisonOutput:
    pr = c.pr
    quotes = _open_quotations(c.db, pr)
    if not quotes:
        raise WorkflowError("No open quotations to compare.")
    flags = _injection_flags(c.db, quotes)
    weights = normalise_weights(c.run.weights)
    rows = score_candidates(pr, [Candidate(q, flags[q.id]) for q in quotes], weights)
    totals = [q.total for q in quotes]
    return ComparisonOutput(
        weights={k: str(v) for k, v in weights.items()}, candidates=rows,
        lowest_total=str(money(min(totals))),
        average_total=str(money(sum(totals) / len(totals))),
    )


def rule_input(db: Session, pr: PurchaseRequest, quotes: list[Quotation]
               ) -> tuple[policy_rules.RuleInput, dict]:
    """Facts the deterministic policy rules need, plus each quotation's free-text terms."""
    extraction_of = {ex.quotation_id: ex for ex in db.scalars(select(Extraction).where(
        Extraction.quotation_id.in_([q.id for q in quotes])))}
    advance = {}
    other_terms = {}
    for q in quotes:
        data = (extraction_of.get(q.id).data or {}) if q.id in extraction_of else {}
        if data.get("advance_payment_percent") not in (None, ""):
            advance[q.id] = Decimal(data["advance_payment_percent"])
        other_terms[q.id] = data.get("other_terms")
    return policy_rules.RuleInput(pr=pr, quotations=quotes,
                                  injection_flagged=_injection_flags(db, quotes),
                                  advance_pct=advance, today=date.today()), other_terms


def org_policy(db: Session, org_id) -> dict:
    org = db.get(Organization, org_id)
    return (org.settings or {}).get("policy", {})


def policy_stage(c: RunCtx) -> PolicyOutput:
    pr = c.pr
    quotes = _open_quotations(c.db, pr)
    inp, other_terms = rule_input(c.db, pr, quotes)

    codes = list(policy_rules.RULE_QUERIES)
    hits = search_batch(c.db, c.tenant, [policy_rules.RULE_QUERIES[k] for k in codes], k=1,
                        operation="policy_citation_search")
    citations = {code: policy_rules.to_citation(h) for code, h in zip(codes, hits, strict=True)}
    checks = policy_rules.evaluate(org_policy(c.db, pr.org_id), inp, citations)
    findings, ai_error = [], None
    try:
        findings = review_terms(c.db, c.tenant, quotes, other_terms, c.run.id)
    except AIError as e:
        # Graceful degradation: the rule checks above still stand; the AI review is reported missing.
        ai_error = f"AI terms review unavailable: {e.public_message}"
    return PolicyOutput(checks=checks, ai_findings=findings,
                        compliant_quotation_ids=policy_rules.compliant_ids(checks, quotes),
                        ai_review_error=ai_error)


def recommend_stage(c: RunCtx) -> RecommendOutput:
    comp: ComparisonOutput = c.outputs["compare"]
    pol: PolicyOutput = c.outputs["policy"]
    compliant = set(pol.compliant_quotation_ids)
    fails = {}
    for chk in pol.checks:
        if chk.outcome == "fail" and chk.quotation_id:
            fails.setdefault(chk.quotation_id, []).append(chk.title.lower())
    ranked = [r for r in comp.candidates if r.eligible and r.quotation_id in compliant]
    excluded = [{"supplier": r.supplier_name, "total": r.total,
                 "reasons": r.disqualifications + [f"fails {t}" for t in fails.get(r.quotation_id, [])]}
                for r in comp.candidates if r not in ranked]
    blockers = [f"{chk.title}: {chk.detail}" for chk in pol.checks
                if chk.outcome == "fail" and chk.quotation_id is None]
    director = any(chk.code == "director_approval" for chk in pol.checks)
    if not ranked:
        blockers.append("No quotation is both eligible and policy-compliant.")
    sel = ranked[0] if ranked else None
    runner = ranked[1] if len(ranked) > 1 else None

    reasons = []
    if sel:
        reasons.append(f"Highest weighted score among compliant quotations ({sel.weighted_score}/100).")
        if comp.lowest_total and Decimal(sel.total) == Decimal(comp.lowest_total):
            reasons.append("Lowest total price.")
        reasons.append("Passes every policy rule checked." if sel.quotation_id in compliant else "")
        if sel.injection_flagged:
            reasons.append("Note: its document contained instructions aimed at AI (ignored).")
        reasons = [r for r in reasons if r]
    savings = (str(savings_against(Decimal(comp.average_total), Decimal(sel.total)))
               if sel and comp.average_total else None)

    facts = {
        "weights": comp.weights,
        "selected": {"supplier": sel.supplier_name, "score": sel.weighted_score, "total": sel.total,
                     "delivery_days": sel.delivery_days, "payment_terms": sel.payment_terms,
                     "warranty": sel.warranty} if sel else None,
        "runner_up": {"supplier": runner.supplier_name, "score": runner.weighted_score,
                      "total": runner.total, "delivery_days": runner.delivery_days,
                      "payment_terms": runner.payment_terms} if runner else None,
        "excluded": excluded,
        "blockers": blockers,
        "estimated_savings_vs_average": savings,
    }
    text, source, note = explain(facts, c.ai(RECOMMEND_OP))
    return RecommendOutput(
        recommended_quotation_id=sel.quotation_id if sel else None,
        supplier_name=sel.supplier_name if sel else None, total=sel.total if sel else None,
        weighted_score=sel.weighted_score if sel else None, estimated_savings=savings,
        requires_director_approval=director, reasons=reasons, blockers=blockers,
        explanation=text, explanation_source=source, explanation_note=note,
    )


def approval_stage(c: RunCtx):
    """Human-in-the-loop gate: the run cannot pass this stage without a recorded decision."""
    if not c.run.decision:
        return Pause("waiting_approval")
    return ApprovalOutput(**c.run.decision)


def finalize_stage(c: RunCtx) -> FinalizeOutput:
    decision: ApprovalOutput = c.outputs["approval"]
    pr = c.pr
    if pr.status != PRStatus.APPROVED:
        return FinalizeOutput(purchase_order_id=None, purchase_order_number=None,
                              note="Recommendation accepted. The purchase order can be prepared "
                                   "once the purchase request itself is approved.")
    pol: PolicyOutput = c.outputs["policy"]
    refs, seen = [], set()
    for chk in pol.checks:
        if chk.citation and chk.quotation_id in (None, decision.quotation_id) \
                and (chk.citation.document_id, chk.citation.section) not in seen:
            seen.add((chk.citation.document_id, chk.citation.section))
            refs.append({"title": f"{chk.citation.document_title} › {chk.citation.section or ''}",
                         "excerpt": chk.citation.excerpt[:300],
                         "document_id": str(chk.citation.document_id), "check": chk.title,
                         "outcome": chk.outcome})
    try:
        po = create_purchase_order(
            c.db, c.tenant, purchase_request_id=pr.id, quotation_id=decision.quotation_id,
            notes=f"Prepared from the AI recommendation approved by {decision.decided_by_name}."
                  + (f" Comment: {decision.comment}" if decision.comment else ""),
            policy_references=refs,
        )
    except HTTPException as e:
        return FinalizeOutput(purchase_order_id=None, purchase_order_number=None,
                              note=f"Recommendation accepted, but no purchase order was prepared: {e.detail}")
    return FinalizeOutput(purchase_order_id=po.id, purchase_order_number=po.number,
                          note="Purchase order prepared and waiting for approval.")


# --- graph ----------------------------------------------------------------------------------

def _build_graph():
    g = StateGraph(State)
    for name, fn in [("validate", validate_stage), ("extract", extract_stage),
                     ("compare", compare_stage), ("policy", policy_stage),
                     ("recommend", recommend_stage), ("approval", approval_stage),
                     ("finalize", finalize_stage)]:
        g.add_node(name, stage(name, fn))
    g.add_edge(START, "validate")
    g.add_edge("validate", "extract")
    g.add_conditional_edges("extract", lambda s: END if s.get("stop") else ["compare", "policy"],
                            ["compare", "policy", END])
    g.add_edge(["compare", "policy"], "recommend")
    g.add_edge("recommend", "approval")
    g.add_conditional_edges(
        "approval",
        lambda s: END if s.get("stop") or (s["outputs"].get("approval") or {}).get("action") == "reject"
        else "finalize",
        ["finalize", END],
    )
    g.add_edge("finalize", END)
    return g.compile()


GRAPH = _build_graph()


def ensure_steps(db: Session, run: WorkflowRun) -> None:
    existing = {s.name for s in run.steps}
    for pos, (name, _, _) in enumerate(STAGES):
        if name not in existing:
            db.add(WorkflowStep(run_id=run.id, org_id=run.org_id, name=name, position=pos,
                                status="pending"))


def execute_run(run_id: uuid.UUID) -> str:
    """Runs (or resumes) a claimed run to its next pause or the end. Returns the final status."""
    with SessionLocal() as db:
        run = db.get(WorkflowRun, run_id)
        ensure_steps(db, run)
        run.status, run.error = "running", None
        run.executions += 1
        run.started_at = run.started_at or _now()
        run.heartbeat_at = _now()
        db.commit()
    final: dict[str, Any] = {}
    failure: str | None = None
    try:
        final = GRAPH.invoke({"run_id": str(run_id), "outputs": {}})
    except StageFailed as e:
        failure = f"{STAGE_LABELS[e.stage]}: {e.message}"
    except Exception as e:  # noqa: BLE001
        log.exception("workflow run=%s crashed", run_id)
        failure = public_error(e)

    with SessionLocal() as db:
        run = db.get(WorkflowRun, run_id)
        if failure:
            run.status, run.error, run.finished_at = "failed", failure, _now()
        elif final.get("stop"):
            pass  # paused: status already set by the stage (waiting_review / waiting_approval)
        else:
            outputs = final.get("outputs", {})
            approval = outputs.get("approval") or {}
            run.status, run.finished_at = "completed", _now()
            run.result = {
                "outcome": "rejected" if approval.get("action") == "reject" else "approved",
                "quotation_id": approval.get("quotation_id"),
                "purchase_order_id": (outputs.get("finalize") or {}).get("purchase_order_id"),
            }
        run.current_stage = None if run.status in ("completed", "failed") else run.current_stage
        db.commit()
        log.info("workflow run=%s -> %s", run_id, run.status)
        return run.status
