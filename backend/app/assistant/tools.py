"""Tools the procurement assistant may use.

Each tool declares the permission it needs and whether it changes data. Permission is checked twice:
the model is only told about tools the user may use, and `run_tool` checks again before running, so
a model that names a tool it was not offered gets "permission denied" (and the attempt is audited).

Read-only tools run immediately. A tool that changes data never does: it validates the request,
resolves names to ids, and returns a *preview*. Only `confirm_tool_call`, triggered by the person
clicking Confirm, performs the change, under that person's own permissions, after re-checking.

Every figure a tool returns is computed in code from the database; the model never does arithmetic.
"""
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.permissions import Permission
from app.db.tenant import TenantContext, scoped
from app.models.enums import POStatus, PRStatus, QuotationStatus, SupplierStatus
from app.models.organization import Organization
from app.models.purchase_order import PurchaseOrder
from app.models.purchase_request import PurchaseRequest
from app.models.quotation import Quotation
from app.models.supplier import Supplier
from app.models.workflow import WorkflowRun, WorkflowStep
from app.services.knowledge import search
from app.services.pricing import money
from app.services.purchase_requests import visible_requests
from app.services.quotations import is_expired
from app.workflows import policy_rules
from app.workflows.scoring import CRITERIA, Candidate, normalise_weights, score_candidates

CONFIRMATION_TTL = timedelta(minutes=30)


class ToolFailed(Exception):
    """The tool could not do what was asked (not found, ambiguous, not allowed by a rule).
    The message is shown to the user and the model, so it must not leak other tenants' data."""


@dataclass
class ToolOutcome:
    summary: str                    # one plain sentence, computed in code
    data: dict                      # structured result shown as a card
    resolved: dict = field(default_factory=dict)
    pending: bool = False           # True for a data-changing tool awaiting confirmation


@dataclass(frozen=True)
class Tool:
    name: str
    label: str
    description: str                # shown to the model
    arguments: str                  # argument guide shown to the model
    permission: Permission
    changes_data: bool
    run: Callable[[Session, TenantContext, dict], ToolOutcome]


def _s(v) -> str | None:
    return None if v is None else str(v)


def _arg(args: dict, name: str, label: str) -> str:
    v = (args.get(name) or "").strip()
    if not v:
        raise ToolFailed(f"Say which {label}.")
    return v[:200]


# --- lookups --------------------------------------------------------------------------------

PR_NUMBER = re.compile(r"PR-\d{4}-\d{3,5}", re.I)


def find_request(db: Session, ctx: TenantContext, ref: str) -> PurchaseRequest:
    """By number (PR-2026-0007) or title words; only requests this user may see."""
    m = PR_NUMBER.search(ref)
    stmt = visible_requests(ctx)
    if m:
        pr = db.scalar(stmt.where(func.upper(PurchaseRequest.number) == m.group(0).upper()))
        if pr is None:
            raise ToolFailed(f"No purchase request {m.group(0).upper()} that you can see.")
        return pr
    matches = db.scalars(stmt.where(PurchaseRequest.title.ilike(f"%{ref}%"))
                         .order_by(PurchaseRequest.created_at.desc()).limit(5)).unique().all()
    if not matches:
        raise ToolFailed(f"No purchase request matching “{ref}” that you can see.")
    if len(matches) > 1:
        raise ToolFailed("Several requests match: " + "; ".join(
            f"{p.number} ({p.title})" for p in matches) + ". Say which one by number.")
    return matches[0]


def open_quotations(db: Session, pr: PurchaseRequest) -> list[Quotation]:
    return list(db.scalars(select(Quotation).where(
        Quotation.org_id == pr.org_id, Quotation.purchase_request_id == pr.id,
        Quotation.status == QuotationStatus.RECEIVED).order_by(Quotation.created_at)).unique())


def policy_failures(db: Session, pr: PurchaseRequest, quotes: list[Quotation]
                    ) -> tuple[dict, dict]:
    """Deterministic policy rules (no AI): quotation id -> failed / warning check details."""
    from app.workflows.engine import org_policy, rule_input  # avoid a cycle at import time

    inp, _ = rule_input(db, pr, quotes)
    fails, warns = {}, {}
    for chk in policy_rules.evaluate(org_policy(db, pr.org_id), inp, {}):
        if chk.quotation_id is None:
            continue
        target = fails if chk.outcome == "fail" else warns if chk.outcome == "warning" else None
        if target is not None:
            target.setdefault(chk.quotation_id, []).append(f"{chk.title}: {chk.detail}")
    return fails, warns


# --- tool 1: supplier information -----------------------------------------------------------

def get_supplier_info(db: Session, ctx: TenantContext, args: dict) -> ToolOutcome:
    name = _arg(args, "supplier", "supplier")
    matches = db.scalars(scoped(Supplier, ctx).where(Supplier.name.ilike(f"%{name}%"))
                         .order_by(Supplier.name).limit(6)).unique().all()
    if not matches:
        raise ToolFailed(f"No supplier named “{name}” in your organization.")
    if len(matches) > 1 and not any(s.name.lower() == name.lower() for s in matches):
        names = [s.name for s in matches]
        return ToolOutcome(summary=f"{len(names)} suppliers match “{name}”: {', '.join(names)}.",
                           data={"matches": names})
    s = next((m for m in matches if m.name.lower() == name.lower()), matches[0])
    orders = db.execute(select(func.count(), func.coalesce(func.sum(PurchaseOrder.total), 0)).where(
        PurchaseOrder.org_id == ctx.org_id, PurchaseOrder.supplier_id == s.id,
        PurchaseOrder.status.in_([POStatus.ISSUED, POStatus.DELIVERED]))).one()
    on_time = (Decimal(s.on_time_delivery_rate) * 100).quantize(Decimal("0.1"))
    data = {
        "supplier_id": str(s.id), "name": s.name, "status": s.status,
        "categories": s.categories, "contact_name": s.contact_name, "email": s.email,
        "phone": s.phone, "payment_terms": s.payment_terms, "notes": (s.notes or "")[:500],
        "rating": _s(s.rating), "on_time_delivery_percent": str(on_time),
        "avg_delivery_delay_days": _s(s.avg_delivery_delay_days),
        "completed_orders": s.completed_orders,
        "orders_issued": orders[0], "order_value": str(money(Decimal(orders[1]))),
        "products": [{"name": p.name, "unit": p.unit, "unit_price": str(p.unit_price),
                      "lead_time_days": p.lead_time_days, "in_stock": p.in_stock}
                     for p in s.products[:8]],
    }
    summary = (f"{s.name} is {s.status}, rated {s.rating}/5 with {on_time}% on-time delivery "
               f"over {s.completed_orders} completed orders; payment terms "
               f"{s.payment_terms or 'not recorded'}.")
    if s.status != SupplierStatus.ACTIVE:
        summary += f" It is {s.status} and must not be selected."
    return ToolOutcome(summary=summary, data=data, resolved={"supplier_id": str(s.id)})


# --- tool 2: policy search ------------------------------------------------------------------

def search_policies(db: Session, ctx: TenantContext, args: dict) -> ToolOutcome:
    query = _arg(args, "query", "policy question")
    hits = search(db, ctx, query, k=4, operation="assistant_policy_search")
    if not hits:
        return ToolOutcome(summary="Your organization has no policy documents to search.",
                           data={"sections": []})
    sections = [{"source_id": f"S{i}", "document_id": str(h.chunk.document_id),
                 "document_title": h.chunk.document.title, "section": h.chunk.section,
                 "excerpt": h.chunk.content[:900]} for i, h in enumerate(hits, start=1)]
    titles = "; ".join(f"{x['document_title']} › {x['section'] or 'introduction'}" for x in sections)
    top = " ".join(sections[0]["excerpt"].split())
    top = top if len(top) <= 280 else top[:280].rsplit(" ", 1)[0] + "…"
    return ToolOutcome(summary=f"Found {len(sections)} relevant policy sections: {titles}. "
                               f"Most relevant: “{top}”",
                       data={"query": query, "sections": sections})


# --- tool 3: compare quotations -------------------------------------------------------------

def compare_quotations(db: Session, ctx: TenantContext, args: dict) -> ToolOutcome:
    pr = find_request(db, ctx, _arg(args, "purchase_request", "purchase request"))
    quotes = open_quotations(db, pr)
    if not quotes:
        raise ToolFailed(f"{pr.number} has no open quotations to compare.")
    org = db.get(Organization, ctx.org_id)
    raw = (org.settings or {}).get("recommendation_weights") or {}
    weights = normalise_weights({k: str(v) for k, v in raw.items() if k in CRITERIA})
    rows = score_candidates(pr, [Candidate(q) for q in quotes], weights)
    fails, warns = policy_failures(db, pr, quotes)
    table = [{
        "rank": r.rank, "supplier": r.supplier_name, "reference": r.reference,
        "quotation_id": str(r.quotation_id), "total": r.total, "delivery_days": r.delivery_days,
        "payment_terms": r.payment_terms, "warranty": r.warranty,
        "weighted_score": r.weighted_score, "eligible": r.eligible,
        "disqualifications": r.disqualifications, "policy_failures": fails.get(r.quotation_id, []),
        "policy_warnings": warns.get(r.quotation_id, []),
    } for r in rows]
    totals = [q.total for q in quotes]
    best = next((t for t in table if t["eligible"] and not t["policy_failures"]), None)
    summary = f"{pr.number} has {len(quotes)} open quotation(s). "
    summary += (f"Best compliant: {best['supplier']} scoring {best['weighted_score']}/100 at "
                f"{pr.currency} {best['total']}." if best else
                "None is both eligible and policy-compliant.")
    blocked = [t["supplier"] for t in table if t["policy_failures"]]
    if blocked:
        summary += f" Failing a policy rule: {', '.join(blocked)}."
    return ToolOutcome(summary=summary, resolved={"purchase_request_id": str(pr.id)}, data={
        "purchase_request": {"id": str(pr.id), "number": pr.number, "title": pr.title,
                             "status": pr.status, "budget": str(pr.estimated_budget),
                             "currency": pr.currency},
        "weights": {k: str(v) for k, v in weights.items()},
        "lowest_total": str(money(min(totals))),
        "average_total": str(money(sum(totals) / len(totals))),
        "quotations": table,
        "note": "Scores are computed in code from the organization's weights. For a full "
                "analysis with AI policy review and approval, run the AI analysis on the request.",
    })


# --- tool 4: prepare a draft purchase order (changes data: needs confirmation) --------------

def _choose_quotation(db: Session, pr: PurchaseRequest, quotes: list[Quotation],
                      wanted: str | None) -> Quotation:
    if wanted:
        w = wanted.lower().strip()
        exact = [q for q in quotes if (q.reference or "").lower() == w]
        named = exact or [q for q in quotes if w in q.supplier.name.lower()
                          or (q.reference and w in q.reference.lower())]
        if len(named) == 1:
            return named[0]
        if not named:
            raise ToolFailed(f"No open quotation on {pr.number} matches “{wanted}”. Open: "
                             + "; ".join(f"{q.supplier.name} ({q.reference or 'no ref'})" for q in quotes))
        raise ToolFailed(f"“{wanted}” matches several quotations; give the quotation reference.")
    # Default: the quotation a person approved in the latest AI analysis, else its recommendation.
    run = db.scalar(select(WorkflowRun).where(
        WorkflowRun.org_id == pr.org_id, WorkflowRun.purchase_request_id == pr.id,
        WorkflowRun.status.in_(["waiting_approval", "completed"])).order_by(WorkflowRun.created_at.desc()))
    decided = None
    if run is not None:
        if (run.result or {}).get("outcome") == "approved":
            decided = run.result.get("quotation_id")
        else:
            step = db.scalar(select(WorkflowStep).where(WorkflowStep.run_id == run.id,
                                                        WorkflowStep.name == "recommend"))
            decided = ((step.output or {}).get("recommended_quotation_id")) if step else None
    if decided:
        q = next((q for q in quotes if str(q.id) == str(decided)), None)
        if q:
            return q
    if len(quotes) == 1:
        return quotes[0]
    raise ToolFailed(f"{pr.number} has {len(quotes)} open quotations. Say which supplier or "
                     "quotation reference to order from.")


def prepare_draft_po(db: Session, ctx: TenantContext, args: dict) -> ToolOutcome:
    pr = find_request(db, ctx, _arg(args, "purchase_request", "purchase request"))
    if pr.status != PRStatus.APPROVED:
        raise ToolFailed(f"{pr.number} is '{pr.status}'. A purchase order needs an approved request.")
    open_po = db.scalar(select(PurchaseOrder.number).where(
        PurchaseOrder.org_id == ctx.org_id, PurchaseOrder.purchase_request_id == pr.id,
        PurchaseOrder.status != POStatus.CANCELLED))
    if open_po:
        raise ToolFailed(f"{pr.number} already has purchase order {open_po}.")
    quotes = open_quotations(db, pr)
    if not quotes:
        raise ToolFailed(f"{pr.number} has no open quotations to order from.")
    q = _choose_quotation(db, pr, quotes, (args.get("quotation") or "").strip() or None)
    if is_expired(q):
        raise ToolFailed(f"The quotation from {q.supplier.name} expired on {q.valid_until}.")
    if q.supplier.status != SupplierStatus.ACTIVE:
        raise ToolFailed(f"{q.supplier.name} is {q.supplier.status}.")
    fails, warns = policy_failures(db, pr, quotes)
    if fails.get(q.id):
        raise ToolFailed(f"The quotation from {q.supplier.name} fails policy: "
                         + "; ".join(fails[q.id]))
    notes = (args.get("notes") or "").strip()[:500] or None
    data = {
        "action": "Create purchase order",
        "purchase_request": {"id": str(pr.id), "number": pr.number, "title": pr.title},
        "supplier": q.supplier.name, "quotation_reference": q.reference,
        "quotation_id": str(q.id), "currency": q.currency,
        "items": [{"product_name": i.product_name, "quantity": str(i.quantity), "unit": i.unit,
                   "unit_price": str(i.unit_price), "line_total": str(i.line_total)} for i in q.items],
        "subtotal": str(q.subtotal), "tax_total": str(q.tax_total),
        "shipping_cost": str(q.shipping_cost), "total": str(q.total),
        "delivery_days": q.delivery_days, "payment_terms": q.payment_terms,
        "warranty": q.warranty, "notes": notes,
        "policy_warnings": warns.get(q.id, []),
        "budget": str(pr.estimated_budget),
    }
    return ToolOutcome(
        summary=(f"Draft purchase order ready for review: {pr.number} from {q.supplier.name}, "
                 f"total {q.currency} {q.total}. Nothing has been created yet."),
        data=data, pending=True,
        resolved={"purchase_request_id": str(pr.id), "quotation_id": str(q.id),
                  "quotation_total": str(q.total), "notes": notes},
    )


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("get_supplier_info", "Supplier information",
         "Look up a supplier in this organization: status, rating, on-time delivery, payment "
         "terms, products and order history.",
         "supplier: the supplier's name (or part of it)",
         Permission.SUPPLIER_READ, False, get_supplier_info),
    Tool("search_policies", "Policy search",
         "Search the organization's procurement policies and return the most relevant sections.",
         "query: what to look for, in plain words",
         Permission.KB_QUERY, False, search_policies),
    Tool("compare_quotations", "Compare quotations",
         "Score the open quotations of a purchase request with the organization's weights and "
         "check them against the policy rules. Returns a ranked table.",
         "purchase_request: the request number, e.g. PR-2026-0007",
         Permission.QUOTATION_READ, False, compare_quotations),
    Tool("prepare_draft_po", "Prepare a draft purchase order",
         "Prepare a purchase order for an approved purchase request from one of its quotations. "
         "This only drafts it: the user must confirm before anything is created.",
         "purchase_request: the request number; quotation: supplier name or quotation reference "
         "(optional: defaults to the approved AI recommendation); notes: optional",
         Permission.PO_CREATE, True, prepare_draft_po),
]}


def tools_for(ctx: TenantContext) -> list[Tool]:
    return [t for t in TOOLS.values() if ctx.can(t.permission)]


@dataclass
class ToolRun:
    tool: str
    status: str            # succeeded | failed | denied | pending_confirmation
    summary: str
    data: dict
    resolved: dict
    error: str | None
    latency_ms: int
    expires_at: datetime | None = None


def run_tool(db: Session, ctx: TenantContext, name: str, args: dict) -> ToolRun:
    start = time.monotonic()

    def done(status, summary, data=None, resolved=None, error=None, expires=None):
        return ToolRun(name, status, summary, data or {}, resolved or {}, error,
                       int((time.monotonic() - start) * 1000), expires)

    tool = TOOLS.get(name)
    if tool is None:
        return done("failed", f"There is no tool called “{name}”.", error="unknown_tool")
    if not ctx.can(tool.permission):
        return done("denied", f"You don't have permission to use “{tool.label}”.",
                    error="permission_denied")
    try:
        out = tool.run(db, ctx, args)
    except ToolFailed as e:
        return done("failed", str(e), error=str(e)[:500])
    except HTTPException as e:
        return done("failed", str(e.detail), error=str(e.detail)[:500])
    if out.pending:
        return done("pending_confirmation", out.summary, out.data, out.resolved,
                    expires=datetime.now(UTC) + CONFIRMATION_TTL)
    return done("succeeded", out.summary, out.data, out.resolved)

