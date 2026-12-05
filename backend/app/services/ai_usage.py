"""AI usage reporting, scoped to one organization. Reads metadata rows only (no content exists)."""
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.tenant import TenantContext
from app.models.ai_request import AIRequest


def _totals(db: Session, where) -> dict:
    row = db.execute(
        select(
            func.count(),
            func.count().filter(AIRequest.status == "success"),
            func.count().filter(AIRequest.status == "failed"),
            func.count().filter(AIRequest.fallback_used.is_(True)),
            func.coalesce(func.sum(AIRequest.input_tokens), 0),
            func.coalesce(func.sum(AIRequest.output_tokens), 0),
            func.coalesce(func.sum(AIRequest.estimated_cost_usd), 0),
            func.avg(AIRequest.latency_ms).filter(AIRequest.status == "success"),
            func.percentile_cont(0.95).within_group(AIRequest.latency_ms)
            .filter(AIRequest.status == "success"),
            func.coalesce(func.sum(AIRequest.attempts - 1), 0),
        ).where(*where)
    ).one()
    total, ok, failed, fallback, tin, tout, cost, avg_ms, p95_ms, retries = row
    return {
        "requests": total,
        "successful": ok,
        "failed": failed,
        "success_rate": round(ok / total, 4) if total else None,
        "fallback_used": fallback,
        "retries": int(retries),
        "input_tokens": int(tin),
        "output_tokens": int(tout),
        "total_tokens": int(tin + tout),
        "estimated_cost_usd": Decimal(cost).quantize(Decimal("0.000001")),
        "avg_latency_ms": int(avg_ms) if avg_ms is not None else None,
        "p95_latency_ms": int(p95_ms) if p95_ms is not None else None,
    }


def usage_summary(db: Session, ctx: TenantContext, days: int = 30) -> dict:
    since = datetime.now(UTC) - timedelta(days=days)
    where = [AIRequest.org_id == ctx.org_id, AIRequest.created_at >= since]

    def grouped(column):
        return [
            {"key": key, "requests": n, "failed": failed, "total_tokens": int(tokens),
             "estimated_cost_usd": Decimal(cost).quantize(Decimal("0.000001")),
             "avg_latency_ms": int(avg) if avg is not None else None}
            for key, n, failed, tokens, cost, avg in db.execute(
                select(
                    column, func.count(), func.count().filter(AIRequest.status == "failed"),
                    func.coalesce(func.sum(AIRequest.total_tokens), 0),
                    func.coalesce(func.sum(AIRequest.estimated_cost_usd), 0),
                    func.avg(AIRequest.latency_ms),
                ).where(*where).group_by(column).order_by(func.count().desc())
            ).all()
        ]

    day = func.date_trunc("day", AIRequest.created_at)
    daily = [
        {"day": d.date().isoformat(), "requests": n, "total_tokens": int(t),
         "estimated_cost_usd": Decimal(c).quantize(Decimal("0.000001"))}
        for d, n, t, c in db.execute(
            select(day, func.count(), func.coalesce(func.sum(AIRequest.total_tokens), 0),
                   func.coalesce(func.sum(AIRequest.estimated_cost_usd), 0))
            .where(*where).group_by(day).order_by(day)
        ).all()
    ]
    errors = [
        {"error_type": et, "count": n}
        for et, n in db.execute(
            select(AIRequest.error_type, func.count())
            .where(*where, AIRequest.status == "failed").group_by(AIRequest.error_type)
        ).all()
    ]
    recent = db.scalars(
        select(AIRequest).where(AIRequest.org_id == ctx.org_id)
        .order_by(AIRequest.created_at.desc()).limit(25)
    ).all()
    return {
        "days": days,
        "totals": _totals(db, where),
        "by_operation": grouped(AIRequest.operation),
        "by_model": grouped(AIRequest.model),
        "errors": errors,
        "daily": daily,
        "recent": [
            {"id": r.id, "created_at": r.created_at, "operation": r.operation, "model": r.model,
             "status": r.status, "fallback_used": r.fallback_used, "attempts": r.attempts,
             "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
             "estimated_cost_usd": r.estimated_cost_usd, "latency_ms": r.latency_ms,
             "error_type": r.error_type, "workflow_run_id": r.workflow_run_id}
            for r in recent
        ],
    }


def dashboard_ai_metrics(db: Session, ctx: TenantContext) -> dict:
    """All-time AI figures for the dashboard tiles."""
    t = _totals(db, [AIRequest.org_id == ctx.org_id])
    return {
        "ai_requests": t["requests"],
        "ai_failed_requests": t["failed"],
        "ai_total_tokens": t["total_tokens"],
        "ai_estimated_cost_usd": t["estimated_cost_usd"],
        "ai_avg_latency_ms": t["avg_latency_ms"],
    }

