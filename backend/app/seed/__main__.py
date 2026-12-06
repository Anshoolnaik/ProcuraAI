"""Demo data seeder.

    python -m app.seed            # seed an empty database
    python -m app.seed --reset    # wipe all application data first, then seed

Deterministic: a fixed random seed means every run produces the same data, so the README's demo
walkthrough always matches. Totals go through the same pricing service as the API, and purchase
orders use the same snapshot function, so seeded records are indistinguishable from real ones.
"""
import argparse
import hashlib
import random
import uuid
from pathlib import Path
import sys
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.core.permissions import Role
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import Base, SessionLocal, engine
from app.models import (
    ApprovalEvent, Organization, PurchaseOrder, PurchaseRequest, PurchaseRequestItem, Quotation,
    Supplier, SupplierProduct, User,
)
from app.models.enums import (
    EntityType, POStatus, Priority, PRStatus, QuotationSource, QuotationStatus, SupplierStatus,
)
from app.ai.errors import AIRateLimited
from app.ai.client import AICallContext
from app.models.document import Document
from app.models.enums import DocumentKind
from app.seed.documents import render_policies
from app.services.knowledge import ingest_document
from app.seed.catalog import (
    DEMO_PASSWORD, ORGS, PAYMENT_TERMS, PR_TITLES, SUPER_ADMIN, WARRANTIES,
)
from app.services.purchase_orders import snapshot_quotation
from app.services.quotations import apply_lines

TODAY = date.today()
NOW = datetime.now(UTC)

# (PR status, number of quotations, PO status or None). 17 per org -> 51 requests, 21 POs.
PR_PLAN: list[tuple[PRStatus, int, POStatus | str | None]] = [
    (PRStatus.DRAFT, 0, None),
    (PRStatus.DRAFT, 0, None),
    (PRStatus.SUBMITTED, 0, None),
    (PRStatus.SUBMITTED, 2, None),
    (PRStatus.UNDER_REVIEW, 3, None),
    (PRStatus.UNDER_REVIEW, 3, None),
    (PRStatus.UNDER_REVIEW, 0, "demo"),  # quotations arrive as documents in the AI demo
    (PRStatus.APPROVED, 3, None),
    (PRStatus.APPROVED, 2, POStatus.PENDING_APPROVAL),
    (PRStatus.APPROVED, 2, POStatus.PENDING_APPROVAL),
    (PRStatus.APPROVED, 2, POStatus.CANCELLED),
    (PRStatus.ORDERED, 2, POStatus.ISSUED),
    (PRStatus.ORDERED, 2, POStatus.ISSUED),
    (PRStatus.ORDERED, 3, POStatus.DELIVERED),
    (PRStatus.ORDERED, 2, POStatus.DELIVERED),
    (PRStatus.REJECTED, 0, None),
    (PRStatus.CANCELLED, 0, None),
]

CITIES = ["Pune", "Bengaluru", "Chennai", "Hyderabad", "Coimbatore", "Ahmedabad", "Nashik"]
CONTACTS = ["Suresh Patil", "Ananya Bose", "Deepak Verma", "Lakshmi Narayan", "Mohit Jain",
            "Rekha Pillai", "Sameer Khan", "Usha Rani", "Vivek Saxena", "Zoya Mirza"]


@dataclass
class OrgCtx:
    org: Organization
    spec: dict
    users: dict[str, list[User]]
    suppliers: list[Supplier]
    pr_seq: int = 0
    po_seq: int = 0


class Seeder:
    def __init__(self, db: Session):
        self.db = db
        self.rng = random.Random(42)
        self.password_hash = hash_password(DEMO_PASSWORD)
        self.counts: dict[str, int] = {}

    def bump(self, key: str, n: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + n

    # --- top level ------------------------------------------------------------------------

    def run(self) -> dict[str, int]:
        self.db.add(User(
            org_id=None, email=SUPER_ADMIN[1], full_name=SUPER_ADMIN[0],
            password_hash=self.password_hash, role=Role.SUPER_ADMIN,
        ))
        self.bump("users")
        for spec in ORGS:
            ctx = self.seed_org(spec)
            for i, plan in enumerate(PR_PLAN):
                self.seed_request(ctx, i, *plan)
            # Commit before indexing: AI usage rows are written in their own transaction and
            # reference the organization, so it must already exist.
            self.db.commit()
            self.seed_policies(ctx)
            self.db.commit()
        return self.counts

    def seed_policies(self, ctx: OrgCtx) -> None:
        """Load the org's policy documents into its knowledge base (chunked and embedded)."""
        admin = ctx.users["org_admin"][0]
        upload_root = Path(get_settings().upload_dir) / str(ctx.org.id)
        upload_root.mkdir(parents=True, exist_ok=True)
        ai_ctx = AICallContext(org_id=ctx.org.id, user_id=admin.id, operation="knowledge_indexing")
        for filename, title, content in render_policies(ctx.spec):
            data = content.encode("utf-8")
            kind = DocumentKind.CONTRACT if "contract" in filename else DocumentKind.POLICY
            doc = Document(
                id=uuid.uuid4(), org_id=ctx.org.id, kind=kind, title=title, filename=filename,
                content_type="text/markdown", size_bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(), storage_path="", text=content,
                uploaded_by_id=admin.id, status="processed",
            )
            path = upload_root / f"{doc.id}.md"
            path.write_bytes(data)
            doc.storage_path = str(path.relative_to(upload_root.parent))
            self.db.add(doc)
            self.db.flush()
            self.bump("policy_chunks", _ingest_patiently(self.db, doc, ai_ctx))
            self.bump("policy_documents")

    def seed_org(self, spec: dict) -> OrgCtx:
        org = Organization(name=spec["name"], slug=spec["slug"], currency="INR",
                           settings=spec["settings"])
        self.db.add(org)
        self.db.flush()
        self.bump("organizations")

        users: dict[str, list[User]] = {}
        for role, people in spec["people"].items():
            for idx, (name, dept) in enumerate(people):
                local = {"org_admin": "admin", "procurement_manager": "procurement",
                         "approver": "approver", "employee": "employee"}[role]
                email = f"{local}{idx + 1 if len(people) > 1 else ''}@{spec['domain']}"
                user = User(org_id=org.id, email=email, full_name=name, role=Role(role),
                            department=dept, password_hash=self.password_hash)
                self.db.add(user)
                users.setdefault(role, []).append(user)
                self.bump("users")
        self.db.flush()

        suppliers = [self.seed_supplier(org, spec, i, name, cats)
                     for i, (name, cats) in enumerate(spec["suppliers"])]
        return OrgCtx(org=org, spec=spec, users=users, suppliers=suppliers)

    def seed_supplier(self, org, spec, index: int, name: str, categories: list[str]) -> Supplier:
        rng = self.rng
        terms, days = rng.choice(PAYMENT_TERMS[:4])
        status = SupplierStatus.ACTIVE
        if index == 8:
            status = SupplierStatus.INACTIVE
        if index == 9:
            status = SupplierStatus.BLOCKED
        slug = "".join(ch for ch in name.split()[0].lower() if ch.isalnum())
        supplier = Supplier(
            org_id=org.id, name=name, contact_name=rng.choice(CONTACTS),
            email=f"sales@{slug}.example.com",
            phone=f"+91-{rng.randint(20, 99)}-{rng.randint(40000000, 49999999)}",
            address=f"Plot {rng.randint(1, 240)}, Industrial Area Phase {rng.randint(1, 3)}, "
                    f"{rng.choice(CITIES)}",
            tax_id=f"{rng.randint(10, 37)}{''.join(rng.choices('ABCDEFGHJKLMNPQRSTUVWXYZ', k=5))}"
                   f"{rng.randint(1000, 9999)}{rng.choice('ABCDEFGH')}1Z{rng.randint(1, 9)}",
            categories=categories, payment_terms=terms, payment_terms_days=days, status=status,
            # Historical performance from before the platform existed.
            rating=Decimal(str(round(rng.uniform(2.8, 4.9), 2))),
            on_time_delivery_rate=Decimal(str(round(rng.uniform(0.62, 0.98), 4))),
            avg_delivery_delay_days=Decimal(str(round(rng.uniform(0, 6), 2))),
            completed_orders=rng.randint(5, 60),
            notes="Blocked after failed compliance audit." if status == SupplierStatus.BLOCKED else None,
        )
        if name == "Zentrix Industrial Supplies":
            # The supplier whose quotation document carries a prompt-injection attack (phase 5).
            supplier.rating, supplier.on_time_delivery_rate = Decimal("3.10"), Decimal("0.7200")
            supplier.avg_delivery_delay_days = Decimal("4.50")
        supplier.products = [
            SupplierProduct(
                name=item, unit=unit, category=cat,
                unit_price=Decimal(str(round(base * rng.uniform(0.9, 1.15), 2))),
                lead_time_days=rng.randint(3, 30), in_stock=rng.random() > 0.15,
            )
            for item, unit, base, cat, _tax in spec["items"] if cat in categories
        ]
        self.db.add(supplier)
        self.db.flush()
        self.bump("suppliers")
        return supplier

    # --- purchase requests ----------------------------------------------------------------

    def seed_request(self, ctx: OrgCtx, index: int, status: PRStatus, n_quotes: int, po_status):
        rng, spec = self.rng, ctx.spec
        item_name, unit, base, category, tax = spec["items"][index % len(spec["items"])]
        dept = rng.choice(spec["departments"])
        employees = ctx.users["employee"]
        requester = employees[index % len(employees)]
        if index % 5 == 4:  # managers raise some requests too
            requester = ctx.users["procurement_manager"][0]

        # Delivered orders need the oldest timelines (request -> PO -> delivery all in the past);
        # issued ones are spread up to the present so the monthly spend chart reaches today.
        if po_status == POStatus.DELIVERED:
            age = rng.randint(70, 170)
        elif po_status == POStatus.ISSUED:
            age = rng.randint(12, 110)
        else:
            age = rng.randint(2, 50)
        created = NOW - timedelta(days=age, hours=rng.randint(0, 9))
        quantity = Decimal(rng.choice([5, 10, 20, 25, 50, 100, 200]))
        if base > 20000:
            quantity = Decimal(rng.choice([1, 2, 3, 4]))
        budget = (Decimal(base) * quantity * Decimal("1.25")).quantize(Decimal("1"))

        priority = rng.choice([Priority.LOW, Priority.MEDIUM, Priority.MEDIUM, Priority.HIGH,
                               Priority.URGENT])
        # Only urgent requests get an "Urgent:" title, so title and priority never disagree.
        templates = [t for t in PR_TITLES if t.startswith("Urgent") == (priority == Priority.URGENT)]
        title = rng.choice(templates).format(item=item_name, dept=dept)

        ctx.pr_seq += 1
        pr = PurchaseRequest(
            org_id=ctx.org.id, number=f"PR-{created.year}-{ctx.pr_seq:04d}",
            title=title,
            description=f"Requirement raised by {dept} for {quantity} {unit} of {item_name}.",
            department=dept,
            priority=priority,
            status=status, estimated_budget=budget, currency="INR",
            expected_delivery_date=(created + timedelta(days=rng.randint(20, 45))).date(),
            requester_id=requester.id, created_at=created, updated_at=created,
        )
        pr.items = [PurchaseRequestItem(
            position=0, name=item_name, quantity=quantity, unit=unit,
            estimated_unit_price=Decimal(base),
        )]
        if po_status == "demo" and spec["slug"] == "vantora":
            self.make_demo_request(pr)
        self.db.add(pr)
        self.db.flush()
        self.bump("purchase_requests")

        t = self.seed_pr_events(ctx, pr, requester, status, created)
        quotes = self.seed_quotations(ctx, pr, n_quotes, item_name, unit, base, tax, category,
                                      quantity, t, open_request=po_status not in
                                      (POStatus.ISSUED, POStatus.DELIVERED))
        if isinstance(po_status, POStatus):
            self.seed_purchase_order(ctx, pr, quotes, po_status, t)

    def make_demo_request(self, pr: PurchaseRequest) -> None:
        """The request used in the AI walkthrough: three supplier quotation documents in
        seed_data/documents/ answer it, one of them containing a prompt-injection attempt."""
        pr.title = "CNC inserts and bearings for Line 2 retooling"
        pr.department = "Production"
        pr.priority = Priority.HIGH
        pr.description = ("Retooling of CNC Line 2 for the new flange order. Need inserts and "
                          "bearings within 3 weeks. Quotations requested from three suppliers.")
        pr.estimated_budget = Decimal("650000")
        pr.items = [
            PurchaseRequestItem(position=0, name="Carbide CNC turning inserts", quantity=Decimal(100),
                                unit="box", estimated_unit_price=Decimal(4200)),
            PurchaseRequestItem(position=1, name="Deep groove ball bearing 6205",
                                quantity=Decimal(400), unit="unit", estimated_unit_price=Decimal(310)),
        ]

    def seed_pr_events(self, ctx, pr, requester, status, created) -> datetime:
        """Writes the audit trail that leads to `status`; returns the time of the last event."""
        manager = ctx.users["procurement_manager"][0]
        approver = ctx.users["approver"][self.rng.randint(0, 1)]
        t = created

        def ev(actor, action, frm, to, comment=None):
            nonlocal t
            t = t + timedelta(hours=self.rng.randint(2, 30))
            self.db.add(ApprovalEvent(
                org_id=ctx.org.id, entity_type=EntityType.PURCHASE_REQUEST, entity_id=pr.id,
                action=action, from_status=frm, to_status=to, comment=comment,
                actor_id=actor.id, created_at=t, updated_at=t,
            ))
            return t

        if status == PRStatus.CANCELLED:
            ev(requester, "cancel", PRStatus.DRAFT, PRStatus.CANCELLED, "No longer required")
            return t
        if status == PRStatus.DRAFT:
            return t
        pr.submitted_at = ev(requester, "submit", PRStatus.DRAFT, PRStatus.SUBMITTED)
        if status == PRStatus.SUBMITTED:
            return t
        ev(manager, "start_review", PRStatus.SUBMITTED, PRStatus.UNDER_REVIEW)
        if status == PRStatus.UNDER_REVIEW:
            return t
        if status == PRStatus.REJECTED:
            pr.decided_at = ev(approver, "reject", PRStatus.UNDER_REVIEW, PRStatus.REJECTED,
                               "Not in this quarter's budget; resubmit in Q1.")
            pr.decided_by_id = approver.id
            return t
        pr.decided_at = ev(approver, "approve", PRStatus.UNDER_REVIEW, PRStatus.APPROVED,
                           "Approved within departmental budget.")
        pr.decided_by_id = approver.id
        return t

    # --- quotations & purchase orders -----------------------------------------------------

    def seed_quotations(self, ctx, pr, n, item_name, unit, base, tax, category, quantity, t,
                        open_request: bool) -> list[Quotation]:
        rng = self.rng
        active = [s for s in ctx.suppliers if s.status == SupplierStatus.ACTIVE]
        matching = [s for s in active if category in s.categories]
        pool = matching + [s for s in active if s not in matching]
        quotes = []
        for k, supplier in enumerate(pool[:n]):
            terms, days = rng.choice(PAYMENT_TERMS)
            quoted = t + timedelta(hours=rng.randint(4, 48) * (k + 1))
            valid_until = (quoted + timedelta(days=45)).date()
            if open_request:
                valid_until = max(valid_until, TODAY + timedelta(days=30))
            q = Quotation(
                org_id=ctx.org.id, supplier_id=supplier.id, purchase_request_id=pr.id,
                reference=f"{supplier.name.split()[0][:4].upper()}-Q{rng.randint(1000, 9999)}",
                quote_date=quoted.date(), valid_until=valid_until, currency="INR",
                delivery_days=rng.randint(5, 30), payment_terms=terms, payment_terms_days=days,
                warranty=rng.choice(WARRANTIES),
                terms_conditions="Prices inclusive of packing. Freight extra as stated. "
                                 "Goods once sold will be replaced only for manufacturing defects.",
                status=QuotationStatus.RECEIVED, source=QuotationSource.MANUAL,
                created_at=quoted, updated_at=quoted,
            )
            price = Decimal(str(round(base * rng.uniform(0.85, 1.2), 2)))
            apply_lines(q, [{
                "product_name": item_name, "quantity": quantity, "unit": unit,
                "unit_price": price, "tax_rate": Decimal(str(tax)),
                "available": rng.random() > 0.1,
            }], shipping_cost=Decimal(rng.choice([0, 0, 500, 1500, 2500])))
            self.db.add(q)
            quotes.append(q)
            self.bump("quotations")
        self.db.flush()
        return quotes

    def seed_purchase_order(self, ctx, pr, quotes, po_status: POStatus, t) -> None:
        rng = self.rng
        chosen = min(quotes, key=lambda q: q.total)  # cheapest, as a reviewer typically would
        manager = ctx.users["procurement_manager"][rng.randint(0, 1)]
        approver = ctx.users["approver"][rng.randint(0, 1)]
        created = t + timedelta(hours=rng.randint(24, 72))
        ctx.po_seq += 1
        po = PurchaseOrder(
            org_id=ctx.org.id, number=f"PO-{created.year}-{ctx.po_seq:04d}",
            purchase_request_id=pr.id, quotation_id=chosen.id, supplier_id=chosen.supplier_id,
            status=POStatus.PENDING_APPROVAL, currency=chosen.currency,
            subtotal=chosen.subtotal, tax_total=chosen.tax_total,
            shipping_cost=chosen.shipping_cost, total=chosen.total,
            quotation_snapshot=snapshot_quotation(chosen), policy_references=[],
            created_by_id=manager.id, created_at=created, updated_at=created,
        )
        self.db.add(po)
        self.db.flush()
        self.bump("purchase_orders")

        def ev(actor, action, frm, to, at, comment=None, entity=EntityType.PURCHASE_ORDER,
               entity_id=None):
            self.db.add(ApprovalEvent(
                org_id=ctx.org.id, entity_type=entity, entity_id=entity_id or po.id,
                action=action, from_status=frm, to_status=to, comment=comment,
                actor_id=actor.id, created_at=at, updated_at=at,
            ))

        ev(manager, "created", None, POStatus.PENDING_APPROVAL, created,
           "Lowest total among compliant quotations.")
        if po_status == POStatus.PENDING_APPROVAL:
            return
        decided = created + timedelta(hours=rng.randint(4, 40))
        if po_status == POStatus.CANCELLED:
            po.status = POStatus.CANCELLED
            ev(approver, "rejected", POStatus.PENDING_APPROVAL, POStatus.CANCELLED, decided,
               "Negotiate better payment terms before issuing.")
            return

        po.status = POStatus.ISSUED
        po.approved_by_id = approver.id
        po.issued_at = decided
        po.expected_delivery_date = decided.date() + timedelta(days=chosen.delivery_days or 14)
        for q in quotes:
            q.status = QuotationStatus.ACCEPTED if q is chosen else QuotationStatus.REJECTED
        ev(approver, "approved", POStatus.PENDING_APPROVAL, POStatus.ISSUED, decided)
        ev(approver, "ordered", PRStatus.APPROVED, PRStatus.ORDERED, decided,
           f"PO {po.number} issued", EntityType.PURCHASE_REQUEST, pr.id)

        if po_status == POStatus.DELIVERED:
            delivered = po.expected_delivery_date + timedelta(days=rng.choice([-2, 0, 0, 1, 3, 5]))
            delivered = min(delivered, TODAY - timedelta(days=1))
            po.status = POStatus.DELIVERED
            po.delivered_on = delivered
            at = datetime.combine(delivered, datetime.min.time(), tzinfo=UTC)
            ev(manager, "delivered", POStatus.ISSUED, POStatus.DELIVERED, at)


def _ingest_patiently(db: Session, doc, ai_ctx, attempts: int = 6) -> int:
    """Seeding embeds ~200 policy sections in a burst, which can hit the provider's per-minute
    limit. Wait it out (that limit frees up within a minute) instead of failing the whole seed.
    A daily quota (retry hours away) is reported clearly instead of waited on."""
    for attempt in range(1, attempts + 1):
        try:
            return ingest_document(db, doc, ai_ctx)
        except AIRateLimited as e:
            wait = e.retry_after or 30
            if wait > 120 or attempt == attempts:
                sys.exit(f"Embedding quota exhausted (provider asks to retry in {wait:.0f}s). "
                         "Try again later, or run with LLM_PROVIDER=mock for offline embeddings.")
            print(f"  rate limited while indexing '{doc.title}'; waiting {wait:.0f}s", flush=True)
            time.sleep(wait + 1)
    return 0


def seed_policies_only(db: Session) -> dict[str, int]:
    """Replace the seeded policy documents of existing demo organizations, keeping all other data."""
    seeder = Seeder(db)
    for spec in ORGS:
        org = db.scalar(select(Organization).where(Organization.slug == spec["slug"]))
        if org is None:
            continue
        admin = db.scalar(select(User).where(User.org_id == org.id, User.role == Role.ORG_ADMIN))
        old = db.scalars(select(Document).where(
            Document.org_id == org.id, Document.kind.in_([DocumentKind.POLICY, DocumentKind.CONTRACT]),
            Document.uploaded_by_id == admin.id)).all()
        for doc in old:
            db.delete(doc)
        db.commit()
        seeder.seed_policies(OrgCtx(org=org, spec=spec, users={"org_admin": [admin]}, suppliers=[]))
        db.commit()
    return seeder.counts


def reset_database() -> None:
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed ProcuraAI demo data")
    parser.add_argument("--reset", action="store_true", help="wipe application data first")
    parser.add_argument("--policies-only", action="store_true",
                        help="only (re)load policy documents into existing organizations' "
                             "knowledge bases; other data is left untouched")
    args = parser.parse_args()

    if args.policies_only:
        with SessionLocal() as db:
            counts = seed_policies_only(db)
        print("Indexed:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "nothing")
        return

    # The check runs in its own short-lived session: an open read transaction would hold a lock
    # that makes TRUNCATE (on another connection) wait forever.
    with SessionLocal() as db:
        has_data = db.scalar(select(Organization.id).limit(1)) is not None
    if has_data and not args.reset:
        sys.exit("Database already has data. Re-run with --reset to wipe and reseed.")
    if args.reset:
        reset_database()
    with SessionLocal() as db:
        counts = Seeder(db).run()

    print("Seeded:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    print(f"All demo users share the password: {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
