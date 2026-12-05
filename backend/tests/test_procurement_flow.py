"""End-to-end procurement flow through the API: request -> review -> approve -> quotations ->
purchase order -> approval -> delivery, plus the dashboard that summarises it."""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from tests.helpers import (
    approved_pr, create_pr, create_quotation, create_supplier, make_team, transition,
)


@pytest.fixture
def team(make_org, make_user, auth):
    return make_team(make_org, make_user, auth, "acme")


def test_full_happy_path(client, team):
    # Employee drafts and submits
    pr = create_pr(client, team.employee)
    assert pr["status"] == "draft"
    assert pr["number"].startswith("PR-") and pr["number"].endswith("-0001")
    assert pr["allowed_actions"] == ["submit", "cancel"]
    transition(client, team.employee, pr["id"], "submit")

    # Manager reviews, approver approves
    transition(client, team.manager, pr["id"], "start_review")
    pr = transition(client, team.approver, pr["id"], "approve", "Within budget")
    assert pr["status"] == "approved"
    assert [e["action"] for e in pr["events"]] == ["submit", "start_review", "approve"]

    # Two suppliers quote
    s1 = create_supplier(client, team.manager, "Steelworks Ltd")
    s2 = create_supplier(client, team.manager, "Metalcraft Co")
    q1 = create_quotation(client, team.manager, s1["id"], pr["id"], unit_price="1450.00")
    q2 = create_quotation(client, team.manager, s2["id"], pr["id"], unit_price="1550.00")
    assert q1["total"] == "85550.00"  # 50 x 1450 = 72500 + 18% = 85550

    # Manager prepares the PO from the cheaper quote; approver issues it
    res = client.post("/purchase-orders", headers=team.manager, json={
        "purchase_request_id": pr["id"], "quotation_id": q1["id"], "notes": "Best price",
    })
    assert res.status_code == 201, res.text
    po = res.json()
    assert po["status"] == "pending_approval"
    assert po["total"] == "85550.00"
    assert po["quotation_snapshot"]["supplier"]["name"] == "Steelworks Ltd"
    assert po["expected_delivery_date"] == (date.today() + timedelta(days=10)).isoformat()

    res = client.post(f"/purchase-orders/{po['id']}/approve", headers=team.approver, json={})
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "issued"

    # Side effects: request ordered, chosen quote accepted, competitor rejected
    assert client.get(f"/purchase-requests/{pr['id']}", headers=team.manager).json()["status"] == "ordered"
    assert client.get(f"/quotations/{q1['id']}", headers=team.manager).json()["status"] == "accepted"
    assert client.get(f"/quotations/{q2['id']}", headers=team.manager).json()["status"] == "rejected"

    # Snapshot is frozen: it keeps the approved price even if data changes later
    detail = client.get(f"/purchase-orders/{po['id']}", headers=team.approver).json()
    assert detail["quotation_snapshot"]["items"][0]["unit_price"] == "1450.00"
    assert [e["action"] for e in detail["events"]] == ["created", "approved"]

    # Late delivery updates supplier performance
    late = (date.today() + timedelta(days=12)).isoformat()
    res = client.post(f"/purchase-orders/{po['id']}/deliver", headers=team.manager,
                      json={"delivered_on": late})
    assert res.status_code == 200, res.text
    supplier = client.get(f"/suppliers/{s1['id']}", headers=team.manager).json()
    assert supplier["completed_orders"] == 1
    assert D(supplier["on_time_delivery_rate"]) == 0
    assert D(supplier["avg_delivery_delay_days"]) == 2

    # Dashboard: spend = PO total; savings vs average quote ((85550 + 91450) / 2 - 85550 = 2950)
    dash = client.get("/dashboard", headers=team.manager).json()
    assert dash["total_purchase_requests"] == 1
    assert dash["active_suppliers"] == 2
    assert dash["approved_purchase_orders"] == 1
    assert dash["total_procurement_spend"] == "85550.00"
    assert dash["estimated_savings"] == "2950.00"
    assert dash["pending_approvals"] == 0


def test_client_supplied_totals_are_ignored(client, team):
    pr = approved_pr(client, team)
    s = create_supplier(client, team.manager)
    q = create_quotation(client, team.manager, s["id"], pr["id"], total="1.00", subtotal="1.00")
    assert q["total"] == "85550.00"


def test_correcting_a_quotation_recomputes_totals(client, team):
    pr = approved_pr(client, team)
    s = create_supplier(client, team.manager)
    q = create_quotation(client, team.manager, s["id"], pr["id"])
    res = client.patch(f"/quotations/{q['id']}", headers=team.manager, json={
        "shipping_cost": "1000.00",
        "items": [{"product_name": "Steel sheet 2mm", "quantity": "40", "unit_price": "1450.00",
                   "tax_rate": "0.18"}],
    })
    assert res.status_code == 200, res.text
    assert res.json()["total"] == "69440.00"  # 58000 + 10440 tax + 1000 shipping


def test_po_requires_approved_request_and_matching_quote(client, team):
    s = create_supplier(client, team.manager)
    pending = create_pr(client, team.employee)
    transition(client, team.employee, pending["id"], "submit")
    q_pending = create_quotation(client, team.manager, s["id"], pending["id"])
    res = client.post("/purchase-orders", headers=team.manager, json={
        "purchase_request_id": pending["id"], "quotation_id": q_pending["id"]})
    assert res.status_code == 409  # request not approved yet

    approved = approved_pr(client, team)
    res = client.post("/purchase-orders", headers=team.manager, json={
        "purchase_request_id": approved["id"], "quotation_id": q_pending["id"]})
    assert res.status_code == 409  # quote belongs to a different request


def test_expired_quote_and_duplicate_po_rejected(client, team):
    pr = approved_pr(client, team)
    s = create_supplier(client, team.manager)
    expired = create_quotation(client, team.manager, s["id"], pr["id"],
                               valid_until=(date.today() - timedelta(days=1)).isoformat())
    res = client.post("/purchase-orders", headers=team.manager, json={
        "purchase_request_id": pr["id"], "quotation_id": expired["id"]})
    assert res.status_code == 409

    good = create_quotation(client, team.manager, s["id"], pr["id"])
    body = {"purchase_request_id": pr["id"], "quotation_id": good["id"]}
    assert client.post("/purchase-orders", headers=team.manager, json=body).status_code == 201
    assert client.post("/purchase-orders", headers=team.manager, json=body).status_code == 409


def test_po_approval_rules(client, team, make_user, auth):
    pr = approved_pr(client, team)
    s = create_supplier(client, team.manager)
    q = create_quotation(client, team.manager, s["id"], pr["id"])
    po = client.post("/purchase-orders", headers=team.manager, json={
        "purchase_request_id": pr["id"], "quotation_id": q["id"]}).json()

    # Managers can prepare but not approve; employees can't even see POs
    assert client.post(f"/purchase-orders/{po['id']}/approve", headers=team.manager, json={}).status_code == 403
    assert client.get(f"/purchase-orders/{po['id']}", headers=team.employee).status_code == 403
    # Rejection needs a reason
    assert client.post(f"/purchase-orders/{po['id']}/reject", headers=team.approver, json={}).status_code == 422
    res = client.post(f"/purchase-orders/{po['id']}/reject", headers=team.approver,
                      json={"comment": "Use framework agreement instead"})
    assert res.json()["status"] == "cancelled"
    # Request is still approved, so a new PO can be prepared
    q2 = create_quotation(client, team.manager, s["id"], pr["id"])
    assert client.post("/purchase-orders", headers=team.manager, json={
        "purchase_request_id": pr["id"], "quotation_id": q2["id"]}).status_code == 201


def test_blocked_supplier_cannot_quote(client, team):
    pr = approved_pr(client, team)
    s = create_supplier(client, team.manager, status="blocked")
    res = client.post("/quotations", headers=team.manager, json={
        "supplier_id": s["id"], "purchase_request_id": pr["id"],
        "items": [{"product_name": "x", "quantity": "1", "unit_price": "1"}]})
    assert res.status_code == 409


def test_supplier_search_filter_and_compare(client, team):
    a = create_supplier(client, team.manager, "Alpha Fasteners", categories=["fasteners"],
                        rating="4.80", payment_terms_days=45,
                        products=[{"name": "Hex bolt M8", "unit_price": "4.50"}])
    b = create_supplier(client, team.manager, "Beta Electricals", categories=["electrical"],
                        rating="3.10")
    create_supplier(client, team.manager, "Gamma Supplies", status="inactive", rating="2.00")

    search = lambda **p: client.get("/suppliers", headers=team.employee, params=p).json()  # noqa: E731
    assert [s["name"] for s in search(q="hex bolt")["items"]] == ["Alpha Fasteners"]  # product match
    assert [s["name"] for s in search(category="electrical")["items"]] == ["Beta Electricals"]
    assert {s["name"] for s in search(min_rating="4")["items"]} == {"Alpha Fasteners"}
    assert search(status="inactive")["total"] == 1
    assert [s["name"] for s in search(sort="rating")["items"]][0] == "Alpha Fasteners"
    cats = client.get("/suppliers/categories", headers=team.employee).json()
    assert {"fasteners", "electrical", "raw-materials"} <= set(cats)

    cmp = client.get("/suppliers/compare", headers=team.manager,
                     params=[("ids", a["id"]), ("ids", b["id"])]).json()
    assert len(cmp["suppliers"]) == 2
    assert cmp["best"]["rating"] == a["id"]
    assert cmp["best"]["payment_terms_days"] == a["id"]
    # Employees can browse suppliers but not see quotation-based comparisons (prices)
    assert client.get("/suppliers/compare", headers=team.employee,
                      params=[("ids", a["id"]), ("ids", b["id"])]).status_code == 403
