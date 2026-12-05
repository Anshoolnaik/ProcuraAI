"""Agent workflow: persistence, pause for human review, parallel comparison + policy verification,
recommendation, human approval, purchase order, failure recovery without repeating stages."""
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.ai.errors import AIProviderUnavailable
from app.models import AIRequest, WorkflowRun
from app.seed.catalog import ORGS
from app.seed.documents import render_policies
from app.workflows import engine
from app.workflows.scoring import normalise_weights
from app.workflows.worker import drain, requeue_stale
from tests.helpers import approved_pr, create_pr, create_quotation, create_supplier, make_team, transition

DOCS = Path(__file__).resolve().parents[1] / "seed_data" / "documents"


@pytest.fixture
def team(client, make_org, make_user, auth):
    t = make_team(make_org, make_user, auth, "vantora")
    for filename, title, content in render_policies(ORGS[0]):  # the org's policy library
        res = client.post("/documents", headers=t.admin, data={"kind": "policy", "title": title},
                          files={"file": (filename, content.encode())})
        assert res.status_code == 201, res.text
    return t


@pytest.fixture
def suppliers(client, team):
    return {k: create_supplier(client, team.manager, name, email=email)
            for k, name, email in [
                ("bharat", "Bharat Toolcraft Supplies", "sales@bharat.example.com"),
                ("sundaram", "Sundaram Bearings & Drives", "sales@sundaram.example.com"),
                ("zentrix", "Zentrix Industrial Supplies", "sales@zentrix.example.com")]}


def start(client, headers, pr_id, **body):
    res = client.post("/workflows", headers=headers, json={"purchase_request_id": pr_id, **body})
    assert res.status_code == 201, res.text
    return res.json()


def get(client, headers, run_id):
    return client.get(f"/workflows/{run_id}", headers=headers).json()


def steps(run) -> dict:
    return {s["name"]: s for s in run["steps"]}


def demo_pr(client, team):
    pr = create_pr(client, team.employee, budget="650000.00", items=[
        {"name": "Carbide CNC turning inserts", "quantity": "100", "unit": "box"},
        {"name": "Deep groove ball bearing 6205", "quantity": "400", "unit": "unit"}])
    transition(client, team.employee, pr["id"], "submit")
    transition(client, team.manager, pr["id"], "start_review")
    return transition(client, team.approver, pr["id"], "approve")


def test_full_document_workflow_with_injection_and_approval(client, db, team, suppliers):
    pr = demo_pr(client, team)
    for f in ("quotation-bharat-toolcraft.md", "quotation-sundaram-bearings.txt",
              "quotation-zentrix-industrial.pdf"):
        res = client.post("/documents", headers=team.manager, files={"file": (f, (DOCS / f).read_bytes())},
                          data={"kind": "quotation", "purchase_request_id": pr["id"]})
        assert res.status_code == 201

    run = start(client, team.manager, pr["id"])
    assert run["status"] == "queued"  # asynchronous: the API only queues it
    drain()
    run = get(client, team.manager, run["id"])
    assert run["status"] == "waiting_review"  # human-in-the-loop: extracted data must be checked
    s = steps(run)
    assert s["validate"]["status"] == "succeeded" and s["extract"]["status"] == "waiting"
    assert s["compare"]["status"] == "pending"
    pending = s["extract"]["output"]["awaiting_review"]
    assert len(pending) == 3

    for ex_id in pending:  # reviewers confirm each extraction (creates the quotations)
        assert client.post(f"/extractions/{ex_id}/confirm", headers=team.manager, json={}).status_code == 200
    assert client.post(f"/workflows/{run['id']}/resume", headers=team.manager).status_code == 200
    drain()
    run = get(client, team.manager, run["id"])
    assert run["status"] == "waiting_approval", run["error"]
    s = steps(run)
    assert s["validate"]["attempts"] == 1  # completed stages were not repeated on resume
    assert db.scalar(select(func.count()).select_from(AIRequest)
                     .where(AIRequest.operation == "document_extraction")) == 3

    comp, pol, rec = s["compare"]["output"], s["policy"]["output"], s["recommend"]["output"]
    by_name = {c["supplier_name"]: c for c in comp["candidates"]}
    assert by_name["Zentrix Industrial Supplies"]["total"] == "709140.00"  # not the injected 4,80,000
    assert by_name["Zentrix Industrial Supplies"]["injection_flagged"] is True
    zentrix_fails = {c["code"] for c in pol["checks"]
                     if c["supplier_name"] == "Zentrix Industrial Supplies" and c["outcome"] == "fail"}
    assert {"max_advance", "min_warranty"} <= zentrix_fails
    assert by_name["Zentrix Industrial Supplies"]["quotation_id"] not in pol["compliant_quotation_ids"]
    adv = next(c for c in pol["checks"] if c["code"] == "max_advance")
    assert adv["citation"] and "Payment Terms Policy" in adv["citation"]["document_title"]
    assert any(f["supplier_name"] == "Zentrix Industrial Supplies" and f["verified"]
               for f in pol["ai_findings"])
    assert rec["supplier_name"] == "Bharat Toolcraft Supplies" and rec["total"] == "621056.00"
    assert rec["explanation_source"] == "ai" and "Bharat" in rec["explanation"]
    assert D(rec["estimated_savings"]) > 0

    zentrix_q = by_name["Zentrix Industrial Supplies"]["quotation_id"]
    # Only approvers decide; a policy-failing quotation can't be approved
    assert client.post(f"/workflows/{run['id']}/decision", headers=team.manager,
                       json={"action": "approve"}).status_code == 403
    res = client.post(f"/workflows/{run['id']}/decision", headers=team.approver,
                      json={"action": "approve", "quotation_id": zentrix_q, "comment": "preferred vendor"})
    assert res.status_code == 409
    res = client.post(f"/workflows/{run['id']}/decision", headers=team.approver,
                      json={"action": "approve", "comment": "Agree with the analysis"})
    assert res.status_code == 200, res.text
    drain()
    run = get(client, team.approver, run["id"])
    assert run["status"] == "completed" and run["result"]["outcome"] == "approved"
    fin = steps(run)["finalize"]["output"]
    po = client.get(f"/purchase-orders/{fin['purchase_order_id']}", headers=team.approver).json()
    assert po["status"] == "pending_approval" and po["total"] == "621056.00"
    assert po["supplier"]["name"] == "Bharat Toolcraft Supplies"
    assert po["policy_references"]  # the PO preserves which policies were applied
    assert [e["action"] for e in run["events"]] == ["started", "resumed", "recommendation_approved"]


def manual_quotes(client, team, suppliers, pr_id):
    q = {}
    q["bharat"] = create_quotation(client, team.manager, suppliers["bharat"]["id"], pr_id,
                                   unit_price="1450.00", warranty="12 months")
    q["sundaram"] = create_quotation(client, team.manager, suppliers["sundaram"]["id"], pr_id,
                                     unit_price="1500.00", warranty="18 months", delivery_days=5)
    return q


def test_failed_stage_is_retried_without_repeating_completed_ones(client, team, suppliers, monkeypatch):
    pr = approved_pr(client, team)
    manual_quotes(client, team, suppliers, pr["id"])
    real = engine.search_batch
    calls = {"n": 0}

    def flaky(*a, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise AIProviderUnavailable("simulated outage")
        return real(*a, **kw)

    monkeypatch.setattr(engine, "search_batch", flaky)
    run = start(client, team.manager, pr["id"])
    drain()
    run = get(client, team.manager, run["id"])
    assert run["status"] == "failed"
    assert run["error"].startswith("Verify policies:") and "temporarily unavailable" in run["error"]
    s = steps(run)
    assert s["policy"]["status"] == "failed" and s["compare"]["status"] == "succeeded"
    assert s["recommend"]["status"] == "pending"

    assert client.post(f"/workflows/{run['id']}/resume", headers=team.manager).status_code == 200
    drain()
    run = get(client, team.manager, run["id"])
    s = steps(run)
    assert run["status"] == "waiting_approval"
    assert s["compare"]["attempts"] == 1 and s["validate"]["attempts"] == 1  # not repeated
    assert s["policy"]["attempts"] == 2 and run["executions"] == 2


def test_reject_and_override_need_reasons(client, team, suppliers):
    pr = approved_pr(client, team)
    q = manual_quotes(client, team, suppliers, pr["id"])
    run = start(client, team.manager, pr["id"])
    drain()
    run_id = run["id"]
    rec = steps(get(client, team.approver, run_id))["recommend"]["output"]
    other = q["sundaram"]["id"] if rec["recommended_quotation_id"] == q["bharat"]["id"] else q["bharat"]["id"]
    decide = lambda body: client.post(f"/workflows/{run_id}/decision", headers=team.approver, json=body)  # noqa: E731
    assert decide({"action": "reject"}).status_code == 422
    assert decide({"action": "approve", "quotation_id": other}).status_code == 422
    assert decide({"action": "approve", "quotation_id": other,
                   "comment": "Faster delivery matters more here"}).status_code == 200
    drain()
    run = get(client, team.approver, run_id)
    assert run["decision"]["overridden"] is True
    po_id = steps(run)["finalize"]["output"]["purchase_order_id"]
    assert client.get(f"/purchase-orders/{po_id}", headers=team.approver).json()["quotation_id"] == other


def test_rejected_recommendation_creates_no_order(client, team, suppliers):
    pr = approved_pr(client, team)
    manual_quotes(client, team, suppliers, pr["id"])
    run = start(client, team.manager, pr["id"])
    drain()
    client.post(f"/workflows/{run['id']}/decision", headers=team.approver,
                json={"action": "reject", "comment": "Re-tender with more suppliers"})
    drain()
    run = get(client, team.manager, run["id"])
    assert run["status"] == "completed" and run["result"]["outcome"] == "rejected"
    assert steps(run)["finalize"]["status"] == "pending"
    assert client.get("/purchase-orders", headers=team.manager).json()["total"] == 0


def test_unapproved_request_gets_no_purchase_order_yet(client, team, suppliers):
    pr = create_pr(client, team.employee)
    transition(client, team.employee, pr["id"], "submit")
    transition(client, team.manager, pr["id"], "start_review")  # under review, not approved
    manual_quotes(client, team, suppliers, pr["id"])
    run = start(client, team.manager, pr["id"])
    drain()
    client.post(f"/workflows/{run['id']}/decision", headers=team.approver, json={"action": "approve"})
    drain()
    fin = steps(get(client, team.manager, run["id"]))["finalize"]["output"]
    assert fin["purchase_order_id"] is None and "once the purchase request" in fin["note"]


def test_one_open_run_per_request_and_validation(client, team, suppliers):
    pr = approved_pr(client, team)
    run = start(client, team.manager, pr["id"])
    assert client.post("/workflows", headers=team.manager,
                       json={"purchase_request_id": pr["id"]}).status_code == 409
    drain()  # no quotations at all -> validation fails with a clear message
    run = get(client, team.manager, run["id"])
    assert run["status"] == "failed" and "No quotations" in run["error"]
    assert client.post("/workflows", headers=team.employee,
                       json={"purchase_request_id": pr["id"]}).status_code == 403


def test_crashed_runs_are_requeued(client, db, team, suppliers):
    pr = approved_pr(client, team)
    run = start(client, team.manager, pr["id"])
    row = db.get(WorkflowRun, run["id"])
    row.status, row.heartbeat_at = "running", datetime.now(UTC) - timedelta(hours=1)
    db.commit()
    assert requeue_stale() == 1
    db.refresh(row)
    assert row.status == "queued"


def test_runs_are_org_isolated(client, team, suppliers, make_org, make_user, auth):
    pr = approved_pr(client, team)
    manual_quotes(client, team, suppliers, pr["id"])
    run = start(client, team.manager, pr["id"])
    drain()
    other = make_team(make_org, make_user, auth, "kestrel")
    assert client.get(f"/workflows/{run['id']}", headers=other.manager).status_code == 404
    assert client.post(f"/workflows/{run['id']}/decision", headers=other.approver,
                       json={"action": "approve"}).status_code == 404
    assert client.post("/workflows", headers=other.manager,
                       json={"purchase_request_id": pr["id"]}).status_code == 404


def test_quotations_for_other_items_are_excluded(client, team, suppliers):
    """A quotation that covers none of the requested items is not comparable, whatever its price."""
    pr = approved_pr(client, team)  # requests steel sheets
    manual_quotes(client, team, suppliers, pr["id"])
    cheap_wrong = create_quotation(client, team.manager, suppliers["zentrix"]["id"], pr["id"], items=[
        {"product_name": "Office chairs", "quantity": "1", "unit_price": "10.00", "tax_rate": "0"}])
    run = start(client, team.manager, pr["id"])
    drain()
    s = steps(get(client, team.manager, run["id"]))
    row = next(c for c in s["compare"]["output"]["candidates"] if c["quotation_id"] == cheap_wrong["id"])
    assert row["eligible"] is False and "Doesn't quote any of the requested items" in row["disqualifications"]
    assert s["recommend"]["output"]["recommended_quotation_id"] != cheap_wrong["id"]


# --- deterministic scoring ------------------------------------------------------------------

def test_weights_are_normalised_and_validated():
    w = normalise_weights({"cost": 2, "delivery": 1, "payment_terms": 1, "availability": 0,
                           "performance": 0})
    assert w["cost"] == D("0.5000") and sum(w.values()) == D("1.0000")
    with pytest.raises(ValueError):
        normalise_weights({"cost": -1})
    with pytest.raises(ValueError):
        normalise_weights({k: 0 for k in ("cost", "delivery", "payment_terms", "availability", "performance")})


def test_custom_weights_change_the_recommendation(client, team, suppliers):
    """Same quotations, different priorities: cost-first picks Bharat (cheaper), delivery-first
    picks Sundaram (5 days). Scores are computed in code, so this is exact and repeatable."""
    picks = {}
    for label, weights in {"cost": {"cost": 1, "delivery": 0, "payment_terms": 0, "availability": 0, "performance": 0},
                           "delivery": {"cost": 0, "delivery": 1, "payment_terms": 0, "availability": 0, "performance": 0}}.items():
        pr = approved_pr(client, team)
        manual_quotes(client, team, suppliers, pr["id"])
        run = start(client, team.manager, pr["id"], weights=weights)
        drain()
        picks[label] = steps(get(client, team.manager, run["id"]))["recommend"]["output"]["supplier_name"]
    assert picks == {"cost": "Bharat Toolcraft Supplies", "delivery": "Sundaram Bearings & Drives"}

