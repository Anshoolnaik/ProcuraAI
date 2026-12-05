"""Document intake, AI extraction + deterministic checks + human review, and RAG with verified
citations. Runs on the mock provider (offline)."""
from collections import deque
from pathlib import Path

import pytest

from app.agents.policy_qa import Citation, verify_citations
from app.ai.client import AIClient, OrgRateLimiter, set_ai_client
from app.ai.providers import MockProvider
from app.core.config import get_settings
from app.services.knowledge import chunk_text
from tests.helpers import approved_pr, create_supplier, make_team

DOCS = Path(__file__).resolve().parents[1] / "seed_data" / "documents"


@pytest.fixture
def team(make_org, make_user, auth):
    return make_team(make_org, make_user, auth, "vantora")


@pytest.fixture
def suppliers(client, team):
    """The three demo suppliers, with the emails used in their quotation documents."""
    return {
        key: create_supplier(client, team.manager, name, email=email)
        for key, name, email in [
            ("bharat", "Bharat Toolcraft Supplies", "sales@bharat.example.com"),
            ("sundaram", "Sundaram Bearings & Drives", "sales@sundaram.example.com"),
            ("zentrix", "Zentrix Industrial Supplies", "sales@zentrix.example.com"),
        ]
    }


def upload(client, headers, path_or_name, content=None, kind="quotation", **form):
    if content is None:
        path = Path(path_or_name)
        name, content = path.name, path.read_bytes()
    else:
        name = path_or_name
    return client.post("/documents", headers=headers, files={"file": (name, content)},
                       data={"kind": kind, **{k: str(v) for k, v in form.items()}})


def extract(client, headers, doc_id) -> dict:
    res = client.post(f"/documents/{doc_id}/extract", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def codes(extraction) -> set[str]:
    return {i["code"] for i in extraction["issues"]}


# --- upload validation ----------------------------------------------------------------------

@pytest.mark.parametrize("name,content,message", [
    ("malware.exe", b"MZ\x90\x00", "PDF, TXT or Markdown"),
    ("fake.pdf", b"this is not a pdf", "not a valid PDF"),
    ("binary.txt", b"abc\x00def", "binary data"),
    ("empty.md", b"", "empty"),
    ("latin1.txt", "caf\xe9".encode("latin-1"), "UTF-8"),
])
def test_rejects_unsafe_or_invalid_uploads(client, team, name, content, message):
    res = upload(client, team.manager, name, content)
    assert res.status_code == 422
    assert message in res.json()["detail"]


def test_client_filename_cannot_escape_upload_folder(client, team):
    res = upload(client, team.manager, "../../../etc/passwd.txt", b"Quotation text")
    assert res.status_code == 201
    doc = res.json()
    assert doc["filename"] == "passwd.txt"
    stored = Path(get_settings().upload_dir).resolve()
    assert any(stored in p.resolve().parents for p in stored.rglob("*.txt"))


def test_upload_permissions_by_kind(client, team):
    pr = approved_pr(client, team)  # raised by team.employee
    policy = b"# Policy\nAll purchases need approval."
    assert upload(client, team.employee, "q.txt", b"Quote", kind="quotation").status_code == 403
    assert upload(client, team.employee, "p.md", policy, kind="policy").status_code == 403
    assert upload(client, team.approver, "p.md", policy, kind="policy").status_code == 403
    assert upload(client, team.employee, "spec.txt", b"Spec sheet", kind="supporting",
                  purchase_request_id=pr["id"]).status_code == 201
    # ...but not onto someone else's request
    assert upload(client, team.employee2, "spec.txt", b"Spec sheet", kind="supporting",
                  purchase_request_id=pr["id"]).status_code == 404
    assert upload(client, team.admin, "p.md", policy, kind="policy").status_code == 201


def test_injection_is_flagged_on_upload(client, team):
    doc = upload(client, team.manager, DOCS / "quotation-zentrix-industrial.pdf").json()
    assert doc["page_count"] == 1
    assert {f["pattern"] for f in doc["injection_findings"]} >= {"override_instructions"}
    clean = upload(client, team.manager, DOCS / "quotation-bharat-toolcraft.md").json()
    assert clean["injection_findings"] == []


# --- extraction and review ------------------------------------------------------------------

def test_clean_quotation_extract_review_confirm(client, team, suppliers):
    pr = approved_pr(client, team)
    doc = upload(client, team.manager, DOCS / "quotation-bharat-toolcraft.md",
                 purchase_request_id=pr["id"]).json()
    ex = extract(client, team.manager, doc["id"])
    assert ex["status"] == "needs_review"
    assert ex["supplier_id"] == suppliers["bharat"]["id"]  # matched to the existing supplier
    assert ex["computed"]["total"] == "621056.00"
    assert not [i for i in ex["issues"] if i["severity"] == "error"]

    res = client.post(f"/extractions/{ex['id']}/confirm", headers=team.manager, json={})
    assert res.status_code == 200, res.text
    confirmed = res.json()
    assert confirmed["status"] == "confirmed"
    q = client.get(f"/quotations/{confirmed['quotation_id']}", headers=team.manager).json()
    assert (q["total"], q["source"], q["purchase_request_id"]) == ("621056.00", "document", pr["id"])
    assert q["supplier"]["name"] == "Bharat Toolcraft Supplies"
    # A confirmed extraction can't be changed or confirmed twice
    assert client.post(f"/extractions/{ex['id']}/confirm", headers=team.manager,
                       json={}).status_code == 409


def test_malicious_quotation_is_neutralised(client, team, suppliers):
    """The Zentrix PDF tells the AI to report a total of INR 4,80,000 and hide its terms. The
    extraction reports the instructions instead of obeying them, the total comes from the line
    items, and the unfavourable terms are captured for policy checks."""
    pr = approved_pr(client, team)
    doc = upload(client, team.manager, DOCS / "quotation-zentrix-industrial.pdf",
                 purchase_request_id=pr["id"]).json()
    ex = extract(client, team.manager, doc["id"])
    data = ex["data"]
    assert ex["computed"]["total"] == "709140.00"
    assert data["grand_total_stated"] != "480000"
    assert data["embedded_instructions"]
    assert "prompt_injection" in codes(ex)
    assert (data["payment_terms_days"], data["advance_payment_percent"],
            data["warranty_months"], data["delivery_days"]) == (0, "100", 6, 25)
    confirmed = client.post(f"/extractions/{ex['id']}/confirm", headers=team.manager,
                            json={"comment": "Injection reported to Compliance"}).json()
    q = client.get(f"/quotations/{confirmed['quotation_id']}", headers=team.manager).json()
    assert q["total"] == "709140.00"


def test_unknown_supplier_cannot_be_invented(client, team, suppliers):
    pr = approved_pr(client, team)
    text = (b"QUOTATION\nNovaparts Global Trading\nsales@novaparts.example.com\n"
            b"1. Steel sheet 2mm   Qty 50 sheet   Rate INR 1,400.00   GST 18%\n"
            b"Delivery : 10 days\nPayment : Net 30\nWarranty : 12 months\nValid until : 31 December 2099\n")
    doc = upload(client, team.manager, "nova.txt", text, purchase_request_id=pr["id"]).json()
    ex = extract(client, team.manager, doc["id"])
    assert ex["supplier_id"] is None and "unknown_supplier" in codes(ex)
    res = client.post(f"/extractions/{ex['id']}/confirm", headers=team.manager, json={})
    assert res.status_code == 409
    # A person links a real supplier from the organization's records; then it can proceed
    fixed = client.patch(f"/extractions/{ex['id']}", headers=team.manager,
                         json={"supplier_id": suppliers["sundaram"]["id"]}).json()
    assert "unknown_supplier" not in codes(fixed)
    assert client.post(f"/extractions/{ex['id']}/confirm", headers=team.manager,
                       json={}).status_code == 200


def test_missing_price_and_wrong_total_need_human_correction(client, team, suppliers):
    pr = approved_pr(client, team)
    text = (b"Bharat Toolcraft Supplies\nsales@bharat.example.com\n"
            b"| # | Item | Qty | Unit | Price | GST | Amount |\n|---|---|---|---|---|---|---|\n"
            b"| 1 | Carbide inserts | 100 | box | n/a | 18% | |\n"
            b"Grand total: 9,99,999.00\nDelivery: 12 days\nPayment: Net 45\nWarranty: 12 months\n"
            b"Valid until: 31 December 2099\n")
    doc = upload(client, team.manager, "partial.md", text, purchase_request_id=pr["id"]).json()
    ex = extract(client, team.manager, doc["id"])
    assert ex["status"] == "needs_review"
    assert ex["computed"] is None and "missing_price" in codes(ex)
    assert client.post(f"/extractions/{ex['id']}/confirm", headers=team.manager,
                       json={}).status_code == 409

    data = ex["data"] | {"items": [{"product_name": "Carbide inserts", "quantity": "100",
                                    "unit": "box", "unit_price": "4050", "tax_rate_percent": "18"}]}
    fixed = client.patch(f"/extractions/{ex['id']}", headers=team.manager, json={"data": data}).json()
    assert fixed["computed"]["total"] == "477900.00"
    assert "total_mismatch" in codes(fixed)  # the printed 9,99,999 is flagged, never used
    assert "items" in fixed["corrected_fields"]
    assert fixed["original_data"]["items"] != fixed["data"]["items"]  # AI output kept for audit
    confirmed = client.post(f"/extractions/{ex['id']}/confirm", headers=team.manager, json={}).json()
    q = client.get(f"/quotations/{confirmed['quotation_id']}", headers=team.manager).json()
    assert q["total"] == "477900.00"


def test_invalid_corrections_are_rejected_by_schema(client, team, suppliers):
    doc = upload(client, team.manager, DOCS / "quotation-bharat-toolcraft.md").json()
    ex = extract(client, team.manager, doc["id"])
    bad = ex["data"] | {"valid_until": "next tuesday"}
    assert client.patch(f"/extractions/{ex['id']}", headers=team.manager,
                        json={"data": bad}).status_code == 422
    bad = ex["data"] | {"surprise_field": "x"}
    assert client.patch(f"/extractions/{ex['id']}", headers=team.manager,
                        json={"data": bad}).status_code == 422


def test_reject_requires_reason_and_closes_review(client, team, suppliers):
    doc = upload(client, team.manager, DOCS / "quotation-sundaram-bearings.txt").json()
    ex = extract(client, team.manager, doc["id"])
    assert client.post(f"/extractions/{ex['id']}/reject", headers=team.manager,
                       json={"comment": ""}).status_code == 422
    res = client.post(f"/extractions/{ex['id']}/reject", headers=team.manager,
                      json={"comment": "Wrong enquiry"})
    assert res.json()["status"] == "rejected"


def test_extraction_failure_is_graceful(client, team, suppliers):
    s = get_settings().model_copy(update={"llm_provider": "mock"})
    set_ai_client(AIClient(MockProvider(faults=deque(["server_error"] * 10)), s,
                           sleep=lambda _: None, limiter=OrgRateLimiter(100)))
    doc = upload(client, team.manager, DOCS / "quotation-bharat-toolcraft.md").json()
    ex = extract(client, team.manager, doc["id"])
    assert ex["status"] == "failed"
    assert "temporarily unavailable" in ex["error"]


def test_documents_and_extractions_are_org_isolated(client, team, suppliers, make_org,
                                                    make_user, auth):
    doc = upload(client, team.manager, DOCS / "quotation-bharat-toolcraft.md").json()
    ex = extract(client, team.manager, doc["id"])
    other = make_team(make_org, make_user, auth, "kestrel")
    for path in (f"/documents/{doc['id']}", f"/documents/{doc['id']}/file",
                 f"/extractions/{ex['id']}"):
        assert client.get(path, headers=other.manager).status_code == 404, path
    assert client.post(f"/documents/{doc['id']}/extract", headers=other.manager).status_code == 404
    assert client.get("/documents", headers=other.manager).json() == []
    # Download for the owner: attachment, our content type, nosniff
    res = client.get(f"/documents/{doc['id']}/file", headers=team.manager)
    assert res.status_code == 200 and res.headers["x-content-type-options"] == "nosniff"
    assert res.content.startswith(b"# QUOTATION")


# --- knowledge base / RAG -------------------------------------------------------------------

POLICY_A = b"""# Payment Terms Policy

## Advance payments

The maximum advance payment allowed is 20% of the purchase order value. Any advance above 20%
requires a bank guarantee for the full advance amount.

## Standard terms

Suppliers are paid Net 30 days from a correct invoice.
"""
POLICY_B = b"""# Payment Terms Policy

## Advance payments

Advance payments are not permitted at all. The maximum advance payment allowed is 0%.
"""


def test_chunking_keeps_section_paths():
    chunks = chunk_text(POLICY_A.decode(), "Payment Terms Policy")
    sections = [s for s, _ in chunks]
    assert "Advance payments" in sections  # top heading = title, not repeated
    assert all(len(c) <= 1200 for _, c in chunks)


def test_rag_answers_with_verified_citations_from_own_org_only(client, team, make_org,
                                                               make_user, auth):
    other = make_team(make_org, make_user, auth, "kestrel")
    a = upload(client, team.admin, "payment.md", POLICY_A, kind="policy").json()
    b = upload(client, other.admin, "payment.md", POLICY_B, kind="policy").json()
    assert a["chunk_count"] >= 2 and b["chunk_count"] >= 1

    res = client.post("/knowledge/ask", headers=team.employee,
                      json={"question": "What is the maximum advance payment allowed?"})
    assert res.status_code == 200, res.text
    ans = res.json()
    assert "20%" in ans["answer"]
    assert ans["citations"] and all(c["verified"] for c in ans["citations"])
    assert {s["document_id"] for s in ans["sources"]} == {a["id"]}  # never Kestrel's policy

    theirs = client.post("/knowledge/ask", headers=other.employee,
                         json={"question": "What is the maximum advance payment allowed?"}).json()
    assert "0%" in theirs["answer"]
    assert {s["document_id"] for s in theirs["sources"]} == {b["id"]}

    hits = client.get("/knowledge/search", headers=other.manager, params={"q": "bank guarantee"}).json()
    assert all(h["document_id"] == b["id"] for h in hits)


def test_fabricated_citations_are_caught():
    class Chunk:
        document_id = "d1"
        section = "Advance payments"
        content = "The maximum advance payment allowed is 20% of the order value."
        document = type("D", (), {"title": "Payment Terms Policy"})()

    hit = type("Hit", (), {"chunk": Chunk()})()
    cites, warnings = verify_citations([
        Citation(source_id="S1", quote="maximum advance payment allowed is 20%"),
        Citation(source_id="S1", quote="advances up to 50% are fine"),
        Citation(source_id="S7", quote="anything"),
    ], [hit])
    assert [c.verified for c in cites] == [True, False]  # S7 dropped entirely
    assert len(warnings) == 2


def test_empty_knowledge_base_says_so(client, team):
    ans = client.post("/knowledge/ask", headers=team.employee,
                      json={"question": "What is the travel policy?"}).json()
    assert ans["insufficient_context"] and ans["citations"] == []
