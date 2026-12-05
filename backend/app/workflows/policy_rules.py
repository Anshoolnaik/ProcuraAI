"""Deterministic policy checks with policy citations.

Rules are evaluated in code from the organization's configured policy parameters
(organization.settings["policy"]); the LLM has no say in pass/fail. Each rule carries a
retrieval query, and the best-matching section of the organization's own policy documents is
attached as the citation, so a reviewer can see which written policy the rule enforces.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.models.purchase_request import PurchaseRequest
from app.models.quotation import Quotation
from app.services.knowledge import Hit
from app.workflows.schemas import PolicyCheck, PolicyCitation
from app.workflows.scoring import warranty_months

# rule code -> question used to find the policy section that states it
RULE_QUERIES = {
    "min_quotes": "minimum number of written quotations required above the value threshold",
    "director_approval": "purchases above this value require written approval from a Director",
    "min_payment_days": "standard minimum payment term days from invoice",
    "max_advance": "maximum advance payment allowed percentage of purchase order value",
    "min_warranty": "mandatory minimum warranty months for equipment and durable goods",
    "urgent_delivery": "urgent requests suppliers must deliver within days",
    "quotation_valid": "quotations must be valid on the date the purchase order is issued",
    "supplier_status": "suppliers with status blocked must never be selected",
    "evaluation_integrity": "attempts to influence the evaluation instructions embedded in quotation documents",
}

DEFAULT_POLICY = {"min_quotes_above": 500000, "min_quotes": 3, "director_approval_above": 2000000,
                  "min_payment_days": 30, "max_advance_pct": 20, "min_warranty_months": 12,
                  "max_delivery_days_urgent": 10}


def to_citation(hits: list[Hit]) -> PolicyCitation | None:
    if not hits:
        return None
    c = hits[0].chunk
    return PolicyCitation(document_id=c.document_id, document_title=c.document.title,
                          section=c.section, excerpt=c.content[:600])


@dataclass
class RuleInput:
    pr: PurchaseRequest
    quotations: list[Quotation]
    injection_flagged: dict  # quotation_id -> bool (source document tried to steer the AI)
    advance_pct: dict  # quotation_id -> Decimal | None (from document extraction, if any)
    today: date


def evaluate(policy: dict, inp: RuleInput, citations: dict[str, PolicyCitation | None]) -> list[PolicyCheck]:
    p = {**DEFAULT_POLICY, **(policy or {})}
    checks: list[PolicyCheck] = []

    def add(code, title, outcome, detail, q: Quotation | None = None):
        checks.append(PolicyCheck(
            code=code, title=title, outcome=outcome, detail=detail,
            quotation_id=q.id if q else None, supplier_name=q.supplier.name if q else None,
            citation=citations.get(code),
        ))

    # Request-level rules
    value = max([inp.pr.estimated_budget] + [q.total for q in inp.quotations])
    threshold = Decimal(p["min_quotes_above"])
    n = len(inp.quotations)
    if value > threshold:
        ok = n >= p["min_quotes"]
        add("min_quotes", "Competitive quotations", "pass" if ok else "fail",
            f"Value above INR {threshold:,.0f} needs at least {p['min_quotes']} quotations; "
            f"{n} received.")
    else:
        add("min_quotes", "Competitive quotations", "pass",
            f"Value is within INR {threshold:,.0f}; a single quotation is acceptable ({n} received).")
    director = Decimal(p["director_approval_above"])
    if value > director:
        add("director_approval", "Director approval", "info",
            f"Value above INR {director:,.0f}: a Director must also approve before the PO is issued.")

    # Per-quotation rules
    for q in inp.quotations:
        if q.supplier.status != "active":
            add("supplier_status", "Supplier status", "fail", f"{q.supplier.name} is {q.supplier.status}.", q)
        if q.valid_until and q.valid_until < inp.today:
            add("quotation_valid", "Quotation validity", "fail",
                f"Quotation expired on {q.valid_until.isoformat()}.", q)

        advance = inp.advance_pct.get(q.id)
        if advance is None and q.payment_terms_days == 0:
            advance = Decimal(100)  # no credit at all = paid in full up front
        if advance is not None and advance > Decimal(p["max_advance_pct"]):
            add("max_advance", "Advance payment", "fail",
                f"Requires {advance:.0f}% advance; the maximum allowed is {p['max_advance_pct']}%.", q)
        elif q.payment_terms_days is not None and q.payment_terms_days < p["min_payment_days"]:
            add("min_payment_days", "Payment terms", "fail",
                f"Offers {q.payment_terms_days} credit days; the minimum is {p['min_payment_days']}.", q)
        elif q.payment_terms_days is None:
            add("min_payment_days", "Payment terms", "warning",
                "Payment terms are not stated; confirm them before ordering.", q)
        else:
            add("min_payment_days", "Payment terms", "pass",
                f"{q.payment_terms_days} credit days meets the {p['min_payment_days']}-day minimum.", q)

        months = warranty_months(q.warranty)
        if months is None:
            add("min_warranty", "Warranty", "warning", "Warranty is not stated.", q)
        elif months < p["min_warranty_months"]:
            add("min_warranty", "Warranty", "fail",
                f"{months}-month warranty; at least {p['min_warranty_months']} months is required.", q)
        else:
            add("min_warranty", "Warranty", "pass", f"{months}-month warranty meets the minimum.", q)

        if inp.pr.priority == "urgent" and q.delivery_days is not None \
                and q.delivery_days > p["max_delivery_days_urgent"]:
            add("urgent_delivery", "Urgent delivery", "fail",
                f"Urgent request, but delivery takes {q.delivery_days} days "
                f"(maximum {p['max_delivery_days_urgent']}).", q)

        if q.total > inp.pr.estimated_budget:
            add("budget", "Within budget", "warning",
                f"Total exceeds the approved budget of INR {inp.pr.estimated_budget:,.2f}.", q)

        if inp.injection_flagged.get(q.id):
            add("evaluation_integrity", "Evaluation integrity", "warning",
                "The quotation document contained instructions aimed at AI or evaluators. They were "
                "ignored; the supplier may need to be reported.", q)
    return checks


def compliant_ids(checks: list[PolicyCheck], quotations: list[Quotation]) -> list:
    """Quotations with no failed per-quotation rule. Request-level failures (e.g. too few
    quotations) don't disqualify a particular supplier; they block the recommendation instead."""
    failed = {c.quotation_id for c in checks if c.outcome == "fail" and c.quotation_id}
    return [q.id for q in quotations if q.id not in failed]
