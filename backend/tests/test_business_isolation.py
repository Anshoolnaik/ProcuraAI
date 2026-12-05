"""Organization isolation for every business resource: another org's data is invisible (404 or
absent from lists), cannot be modified, and cannot be linked into your own records."""
import pytest

from tests.helpers import (
    approved_pr, create_pr, create_quotation, create_supplier, make_team,
)


@pytest.fixture
def two_orgs(client, make_org, make_user, auth):
    acme = make_team(make_org, make_user, auth, "acme")
    globex = make_team(make_org, make_user, auth, "globex")
    # Acme has a full set of data: supplier, approved PR, quote, pending PO
    supplier = create_supplier(client, acme.manager, "Acme Only Supplier")
    pr = approved_pr(client, acme)
    quote = create_quotation(client, acme.manager, supplier["id"], pr["id"])
    po = client.post("/purchase-orders", headers=acme.manager, json={
        "purchase_request_id": pr["id"], "quotation_id": quote["id"]}).json()
    return acme, globex, {"supplier": supplier, "pr": pr, "quote": quote, "po": po}


def test_lists_never_include_other_org_data(client, two_orgs):
    _, globex, _ = two_orgs
    for path in ("/suppliers", "/purchase-requests", "/quotations", "/purchase-orders"):
        res = client.get(path, headers=globex.manager)
        assert res.status_code == 200, path
        assert res.json()["total"] == 0, path


def test_direct_access_by_id_returns_404(client, two_orgs):
    _, globex, acme_data = two_orgs
    for path in (
        f"/suppliers/{acme_data['supplier']['id']}",
        f"/suppliers/{acme_data['supplier']['id']}/quotations",
        f"/purchase-requests/{acme_data['pr']['id']}",
        f"/quotations/{acme_data['quote']['id']}",
        f"/purchase-orders/{acme_data['po']['id']}",
    ):
        assert client.get(path, headers=globex.manager).status_code == 404, path


def test_cannot_modify_other_org_records(client, two_orgs):
    _, globex, d = two_orgs
    assert client.patch(f"/suppliers/{d['supplier']['id']}", headers=globex.manager,
                        json={"rating": "0"}).status_code == 404
    assert client.patch(f"/quotations/{d['quote']['id']}", headers=globex.manager,
                        json={"shipping_cost": "0"}).status_code == 404
    assert client.post(f"/purchase-requests/{d['pr']['id']}/transitions", headers=globex.approver,
                       json={"action": "reject", "comment": "x"}).status_code == 404
    assert client.post(f"/purchase-orders/{d['po']['id']}/approve", headers=globex.approver,
                       json={}).status_code == 404


def test_cannot_link_other_org_records(client, two_orgs):
    _, globex, d = two_orgs
    own_pr = approved_pr(client, globex)
    own_supplier = create_supplier(client, globex.manager, "Globex Supplier")
    item = [{"product_name": "x", "quantity": "1", "unit_price": "1"}]
    # Quote from Acme's supplier into Globex's request
    assert client.post("/quotations", headers=globex.manager, json={
        "supplier_id": d["supplier"]["id"], "purchase_request_id": own_pr["id"], "items": item,
    }).status_code == 404
    # Quote from own supplier into Acme's request
    assert client.post("/quotations", headers=globex.manager, json={
        "supplier_id": own_supplier["id"], "purchase_request_id": d["pr"]["id"], "items": item,
    }).status_code == 404
    # PO using Acme's quotation
    assert client.post("/purchase-orders", headers=globex.manager, json={
        "purchase_request_id": own_pr["id"], "quotation_id": d["quote"]["id"],
    }).status_code == 404
    # Comparison including another org's supplier
    assert client.get("/suppliers/compare", headers=globex.manager, params=[
        ("ids", own_supplier["id"]), ("ids", d["supplier"]["id"])]).status_code == 404


def test_dashboard_counts_only_own_org(client, two_orgs):
    acme, globex, _ = two_orgs
    create_pr(client, globex.employee)
    g = client.get("/dashboard", headers=globex.manager).json()
    a = client.get("/dashboard", headers=acme.manager).json()
    assert g["total_purchase_requests"] == 1
    assert g["active_suppliers"] == 0
    assert g["pending_po_approvals"] == 0
    assert a["total_purchase_requests"] == 1
    assert a["pending_po_approvals"] == 1
