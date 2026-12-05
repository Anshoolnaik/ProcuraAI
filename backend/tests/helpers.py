"""API-level helpers so tests read like the business flow."""
from dataclasses import dataclass
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.core.permissions import Role


@dataclass
class Team:
    """One organization with a logged-in user per tenant role."""
    org: object
    admin: dict
    manager: dict
    employee: dict
    approver: dict
    employee2: dict
    users: dict


def make_team(make_org, make_user, auth, slug: str) -> Team:
    org = make_org(slug)
    users = {
        "admin": make_user(Role.ORG_ADMIN, org),
        "manager": make_user(Role.PROCUREMENT_MANAGER, org),
        "employee": make_user(Role.EMPLOYEE, org),
        "approver": make_user(Role.APPROVER, org),
        "employee2": make_user(Role.EMPLOYEE, org, email=f"employee2@{slug}.example.com"),
    }
    return Team(org=org, users=users, **{k: auth(u) for k, u in users.items()})


def create_supplier(client: TestClient, headers: dict, name: str = "Steelworks Ltd", **extra) -> dict:
    body = {
        "name": name, "email": f"sales@{name.split()[0].lower()}.example.com",
        "categories": ["raw-materials"], "payment_terms": "Net 30", "payment_terms_days": 30,
        "rating": "4.20",
        "products": [{"name": "Steel sheet 2mm", "unit": "sheet", "unit_price": "1500.00"}],
        **extra,
    }
    res = client.post("/suppliers", headers=headers, json=body)
    assert res.status_code == 201, res.text
    return res.json()


def create_pr(client: TestClient, headers: dict, budget: str = "100000.00", **extra) -> dict:
    body = {
        "title": "Steel sheets for line 3", "department": "Production", "priority": "high",
        "estimated_budget": budget,
        "expected_delivery_date": (date.today() + timedelta(days=30)).isoformat(),
        "items": [{"name": "Steel sheet 2mm", "quantity": "50", "unit": "sheet",
                   "estimated_unit_price": "1600.00"}],
        **extra,
    }
    res = client.post("/purchase-requests", headers=headers, json=body)
    assert res.status_code == 201, res.text
    return res.json()


def transition(client, headers, pr_id, action, comment=None, expect=200) -> dict:
    res = client.post(
        f"/purchase-requests/{pr_id}/transitions", headers=headers,
        json={"action": action, "comment": comment},
    )
    assert res.status_code == expect, res.text
    return res.json()


def approved_pr(client, team: Team) -> dict:
    pr = create_pr(client, team.employee)
    transition(client, team.employee, pr["id"], "submit")
    transition(client, team.manager, pr["id"], "start_review")
    return transition(client, team.approver, pr["id"], "approve")


def create_quotation(client, headers, supplier_id, pr_id, unit_price="1450.00", **extra) -> dict:
    body = {
        "supplier_id": supplier_id, "purchase_request_id": pr_id, "reference": "Q-1",
        "valid_until": (date.today() + timedelta(days=30)).isoformat(),
        "delivery_days": 10, "payment_terms": "Net 30", "payment_terms_days": 30,
        "items": [{"product_name": "Steel sheet 2mm", "quantity": "50", "unit": "sheet",
                   "unit_price": unit_price, "tax_rate": "0.18"}],
        **extra,
    }
    res = client.post("/quotations", headers=headers, json=body)
    assert res.status_code == 201, res.text
    return res.json()
