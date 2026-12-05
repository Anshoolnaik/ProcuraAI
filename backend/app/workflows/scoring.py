"""Deterministic supplier scoring. No AI is involved: the same quotations and weights always give
the same scores, and every figure can be traced to a quotation or supplier record.

Each criterion is normalised to 0..1 (1 = best among the candidates):
  cost          lowest total / this total
  delivery      fastest quoted days / these days         (missing = 0)
  payment_terms these credit days / longest credit days   (advance payment = 0, missing = 0)
  availability  share of quoted lines available  x  share of requested items covered
  performance   0.7 x on-time delivery rate + 0.3 x rating / 5
The weighted score is sum(weight x criterion) x 100, with weights normalised to sum to 1.
"""
import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.models.enums import SupplierStatus
from app.models.purchase_request import PurchaseRequest
from app.models.quotation import Quotation
from app.services.pricing import money
from app.workflows.schemas import CandidateScore

CRITERIA = ("cost", "delivery", "payment_terms", "availability", "performance")
DEFAULT_WEIGHTS = {"cost": "0.40", "delivery": "0.20", "payment_terms": "0.10",
                   "availability": "0.10", "performance": "0.20"}
FOUR = Decimal("0.0001")
ONE = Decimal("1")
ZERO = Decimal("0")


def normalise_weights(raw: dict | None) -> dict[str, Decimal]:
    w = {k: Decimal(str((raw or {}).get(k, DEFAULT_WEIGHTS[k]))) for k in CRITERIA}
    if any(v < 0 for v in w.values()):
        raise ValueError("Weights cannot be negative")
    total = sum(w.values())
    if total == 0:
        raise ValueError("At least one weight must be positive")
    return {k: (v / total).quantize(FOUR) for k, v in w.items()}


_WORDS = re.compile(r"[a-z0-9]+")


def _tokens(s: str) -> set[str]:
    return {w for w in _WORDS.findall(s.lower()) if len(w) > 2}


def coverage(pr: PurchaseRequest, quotation: Quotation) -> Decimal:
    """Share of requested items that some quoted line plausibly covers (half the words match)."""
    if not pr.items:
        return ONE
    quoted = [_tokens(i.product_name) for i in quotation.items]
    covered = 0
    for item in pr.items:
        want = _tokens(item.name)
        if want and any(len(want & q) / len(want) >= Decimal("0.5") for q in quoted):
            covered += 1
    return Decimal(covered) / Decimal(len(pr.items))


@dataclass
class Candidate:
    quotation: Quotation
    injection_flagged: bool = False


def score_candidates(pr: PurchaseRequest, candidates: list[Candidate],
                     weights: dict[str, Decimal], today: date | None = None) -> list[CandidateScore]:
    today = today or date.today()
    if not candidates:
        return []
    qs = [c.quotation for c in candidates]
    min_total = min(q.total for q in qs)
    days = [q.delivery_days for q in qs if q.delivery_days is not None]
    min_days = min(days) if days else None
    credit = [q.payment_terms_days for q in qs if q.payment_terms_days is not None]
    max_credit = max(credit) if credit else 0

    rows = []
    for c in candidates:
        q, s = c.quotation, c.quotation.supplier
        crit: dict[str, Decimal] = {}
        crit["cost"] = (min_total / q.total) if q.total > 0 else ONE
        if q.delivery_days is None or min_days is None:
            crit["delivery"] = ZERO
        else:
            crit["delivery"] = ONE if q.delivery_days == 0 else Decimal(max(min_days, 1)) / Decimal(max(q.delivery_days, 1))
        crit["payment_terms"] = (Decimal(q.payment_terms_days or 0) / Decimal(max_credit)
                                 if max_credit else ONE)
        available = (Decimal(sum(1 for i in q.items if i.available)) / Decimal(len(q.items))
                     if q.items else ZERO)
        crit["availability"] = available * coverage(pr, q)
        crit["performance"] = (Decimal("0.7") * Decimal(s.on_time_delivery_rate)
                               + Decimal("0.3") * Decimal(s.rating) / 5)
        crit = {k: min(ONE, max(ZERO, v)).quantize(FOUR) for k, v in crit.items()}
        weighted = (sum(weights[k] * crit[k] for k in CRITERIA) * 100).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP)

        disq, notes = [], []
        if s.status != SupplierStatus.ACTIVE:
            disq.append(f"Supplier is {s.status}")
        if q.valid_until and q.valid_until < today:
            disq.append(f"Quotation expired on {q.valid_until.isoformat()}")
        covered = coverage(pr, q)
        if covered == 0:
            # Quoting for something else entirely: not comparable with the request at all.
            disq.append("Doesn't quote any of the requested items")
        elif crit["availability"] < ONE:
            notes.append("Does not cover every requested item as available")
        if pr.expected_delivery_date and q.delivery_days is not None:
            arrival = date.fromordinal(today.toordinal() + q.delivery_days)
            if arrival > pr.expected_delivery_date:
                notes.append(f"Would arrive about {arrival.isoformat()}, after the needed-by date "
                             f"{pr.expected_delivery_date.isoformat()}")
        rows.append(CandidateScore(
            quotation_id=q.id, supplier_id=s.id, supplier_name=s.name, reference=q.reference,
            total=str(money(q.total)), delivery_days=q.delivery_days, payment_terms=q.payment_terms,
            payment_terms_days=q.payment_terms_days, warranty=q.warranty,
            availability=str(crit["availability"]), performance=str(crit["performance"]),
            criteria={k: str(v) for k, v in crit.items()}, weighted_score=str(weighted), rank=0,
            eligible=not disq, disqualifications=disq, notes=notes,
            injection_flagged=c.injection_flagged,
        ))
    # Rank: eligible first, then higher score, then lower total (deterministic tie-break)
    rows.sort(key=lambda r: (not r.eligible, -Decimal(r.weighted_score), Decimal(r.total),
                             r.supplier_name))
    for i, r in enumerate(rows, start=1):
        r.rank = i
    return rows


def warranty_months(text: str | None) -> int | None:
    if not text:
        return None
    t = text.lower()
    m = re.search(r"(\d+)\s*(month|months|mo)\b", t)
    if m:
        return int(m.group(1))
    y = re.search(r"(\d+)\s*(year|years|yr)\b", t)
    return int(y.group(1)) * 12 if y else None
