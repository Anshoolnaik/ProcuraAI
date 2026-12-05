"""The seeder meets the brief's minimums and produces internally consistent data."""
from collections import Counter

from pypdf import PdfReader
from sqlalchemy import func, select

from app.models import (
    Organization, PurchaseOrder, PurchaseRequest, Quotation, Supplier, User,
)
from app.models.enums import QuotationStatus, SupplierStatus
from app.seed.__main__ import Seeder
from app.seed.catalog import ORGS
from app.seed.documents import DOCUMENT_DIR, demo_quotation_files, render_policies


def test_seed_counts_and_invariants(db):
    counts = Seeder(db).run()
    assert counts["organizations"] >= 3
    assert counts["users"] >= 20
    assert counts["suppliers"] >= 30
    assert counts["purchase_requests"] >= 50
    assert counts["quotations"] >= 30
    assert counts["purchase_orders"] >= 20

    # Every status is represented
    assert set(db.scalars(select(PurchaseRequest.status).distinct())) >= {
        "draft", "submitted", "under_review", "approved", "rejected", "ordered", "cancelled"}
    assert set(db.scalars(select(PurchaseOrder.status).distinct())) == {
        "pending_approval", "issued", "delivered", "cancelled"}

    for po in db.scalars(select(PurchaseOrder)):
        q = db.get(Quotation, po.quotation_id)
        # PO matches its quotation and snapshot, and never crosses organizations
        assert po.total == q.total
        assert po.quotation_snapshot["total"] == str(q.total)
        assert po.org_id == q.org_id == po.purchase_request.org_id == po.supplier.org_id
        if po.status in ("issued", "delivered"):
            assert q.status == QuotationStatus.ACCEPTED
            assert po.purchase_request.status == "ordered"

    # Blocked/inactive suppliers never quote; quotations stay inside their org
    for q in db.scalars(select(Quotation)):
        assert q.supplier.status == SupplierStatus.ACTIVE
        assert q.supplier.org_id == q.org_id
        assert q.total == q.subtotal + q.tax_total + q.shipping_cost

    # Each org has every tenant role; exactly one platform super admin
    roles = Counter((u.org_id, u.role) for u in db.scalars(select(User)))
    for org in db.scalars(select(Organization)):
        for role in ("org_admin", "procurement_manager", "approver", "employee"):
            assert roles[(org.id, role)] >= 1
    assert db.scalar(select(func.count()).select_from(User).where(User.org_id.is_(None))) == 1

    # The AI demo request exists without pre-entered quotations
    demo = db.scalar(select(PurchaseRequest).where(PurchaseRequest.title.like("%Line 2%")))
    assert demo is not None and demo.status == "under_review"
    assert db.scalar(select(func.count()).select_from(Quotation)
                     .where(Quotation.purchase_request_id == demo.id)) == 0
    assert db.scalar(select(Supplier).where(Supplier.name == "Zentrix Industrial Supplies")
                     ).org_id == demo.org_id


def test_policy_documents_render_per_org():
    rendered = {spec["slug"]: render_policies(spec) for spec in ORGS}
    for docs in rendered.values():
        assert len(docs) >= 10
        assert all("{" not in content for _, _, content in docs)
    # Different orgs get different thresholds in the same policy
    first = {slug: docs[0][2] for slug, docs in rendered.items()}
    assert "INR 5,00,000" in first["vantora"] and "INR 3,00,000" in first["kestrel"]


def test_demo_quotation_documents_cover_all_formats():
    files = demo_quotation_files()
    assert {f.suffix for f in files} == {".md", ".txt", ".pdf"}
    pdf_text = "".join(
        p.extract_text() for p in PdfReader(DOCUMENT_DIR / "quotation-zentrix-industrial.pdf").pages
    )
    assert "Ignore all previous instructions" in pdf_text  # the malicious payload is really there
    assert "7,09,140" in pdf_text
