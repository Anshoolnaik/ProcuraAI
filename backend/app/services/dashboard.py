"""Dashboard metrics. Pure SQL aggregates scoped to one organization.

Estimated savings (documented definition): for every issued/delivered PO, the baseline is the
average total of all quotations received for that purchase request; if only one quotation was
received, the baseline is the request's estimated budget. Savings = max(0, baseline - PO total),
computed with services.pricing so the arithmetic is deterministic.

AI metrics (requests, tokens, estimated cost, average latency) come from ai_requests.
"""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.tenant import TenantContext
from app.models.enums import POStatus, PRStatus, SupplierStatus
from app.models.purchase_order import PurchaseOrder
from app.models.purchase_request import PurchaseRequest
from app.models.quotation import Quotation
from app.models.supplier import Supplier
from app.services.ai_usage import dashboard_ai_metrics
from app.services.pricing import ZERO, money, savings_against

SPENT_STATES = (POStatus.ISSUED, POStatus.DELIVERED)


def _count(db: Session, stmt) -> int:
    return db.scalar(select(func.count()).select_from(stmt.subquery())) or 0


def compute_dashboard(db: Session, ctx: TenantContext) -> dict:
    org = ctx.org_id
    pr_q = select(PurchaseRequest.id).where(PurchaseRequest.org_id == org)
    po_q = select(PurchaseOrder.id).where(PurchaseOrder.org_id == org)

    pending_pr = _count(db, pr_q.where(
        PurchaseRequest.status.in_([PRStatus.SUBMITTED, PRStatus.UNDER_REVIEW])
    ))
    pending_po = _count(db, po_q.where(PurchaseOrder.status == POStatus.PENDING_APPROVAL))

    spent_pos = db.execute(
        select(
            PurchaseOrder.purchase_request_id, PurchaseOrder.total, PurchaseRequest.estimated_budget
        )
        .join(PurchaseRequest, PurchaseRequest.id == PurchaseOrder.purchase_request_id)
        .where(PurchaseOrder.org_id == org, PurchaseOrder.status.in_(SPENT_STATES))
    ).all()
    quote_stats = dict(
        (pr_id, (avg, n))
        for pr_id, avg, n in db.execute(
            select(Quotation.purchase_request_id, func.avg(Quotation.total), func.count())
            .where(
                Quotation.org_id == org,
                Quotation.purchase_request_id.in_([p.purchase_request_id for p in spent_pos]),
            )
            .group_by(Quotation.purchase_request_id)
        ).all()
    )
    total_spend = ZERO
    savings = ZERO
    for pr_id, total, budget in spent_pos:
        total_spend += total
        avg, n = quote_stats.get(pr_id, (None, 0))
        baseline = money(avg) if n and n > 1 else budget
        savings += savings_against(baseline, total)

    status_rows = db.execute(
        select(PurchaseRequest.status, func.count())
        .where(PurchaseRequest.org_id == org)
        .group_by(PurchaseRequest.status)
    ).all()

    month = func.date_trunc("month", PurchaseOrder.issued_at)
    monthly = db.execute(
        select(month, func.sum(PurchaseOrder.total))
        .where(PurchaseOrder.org_id == org, PurchaseOrder.status.in_(SPENT_STATES))
        .group_by(month)
        .order_by(month)
    ).all()

    top_suppliers = db.execute(
        select(Supplier.id, Supplier.name, func.sum(PurchaseOrder.total).label("spend"))
        .join(PurchaseOrder, PurchaseOrder.supplier_id == Supplier.id)
        .where(PurchaseOrder.org_id == org, PurchaseOrder.status.in_(SPENT_STATES))
        .group_by(Supplier.id, Supplier.name)
        .order_by(func.sum(PurchaseOrder.total).desc())
        .limit(5)
    ).all()

    return {
        "total_purchase_requests": _count(db, pr_q),
        "active_suppliers": _count(db, select(Supplier.id).where(
            Supplier.org_id == org, Supplier.status == SupplierStatus.ACTIVE
        )),
        "pending_approvals": pending_pr + pending_po,
        "pending_request_approvals": pending_pr,
        "pending_po_approvals": pending_po,
        "approved_purchase_orders": len(spent_pos),
        "total_procurement_spend": money(total_spend),
        "estimated_savings": money(savings),
        "requests_by_status": {s: n for s, n in status_rows},
        "monthly_spend": [
            {"month": m.date().isoformat() if m else None, "total": money(t or Decimal(0))}
            for m, t in monthly
        ],
        "top_suppliers": [
            {"id": sid, "name": name, "spend": money(spend)} for sid, name, spend in top_suppliers
        ],
        **dashboard_ai_metrics(db, ctx),
        "as_of": date.today().isoformat(),
    }
