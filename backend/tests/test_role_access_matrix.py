"""Every tenant role against every read endpoint, so a role/permission mismatch (like an Org Admin
holding pr:read_all but being refused a single request) is caught for all roles at once."""
import pytest

from tests.helpers import approved_pr, create_quotation, create_supplier, make_team

# role -> expected status for each read endpoint
MATRIX = {
    #               PR list  PR detail  suppliers  quotations  POs   dashboard
    "admin":       (200,     200,       200,       200,        200,  200),
    "manager":     (200,     200,       200,       200,        200,  200),
    "approver":    (200,     200,       200,       200,        200,  200),
    "employee":    (200,     404,       200,       403,        403,  403),  # 404: not their request
}


@pytest.fixture
def world(client, make_org, make_user, auth):
    team = make_team(make_org, make_user, auth, "acme")
    pr = approved_pr(client, team)  # raised by team.employee
    supplier = create_supplier(client, team.manager)
    create_quotation(client, team.manager, supplier["id"], pr["id"])
    return team, pr


@pytest.mark.parametrize("role", MATRIX)
def test_read_access_by_role(client, world, role):
    team, pr = world
    headers = getattr(team, role)
    if role == "employee":
        headers = team.employee2  # an employee who did NOT raise the request
    paths = ["/purchase-requests", f"/purchase-requests/{pr['id']}", "/suppliers", "/quotations",
             "/purchase-orders", "/dashboard"]
    got = tuple(client.get(p, headers=headers).status_code for p in paths)
    assert got == MATRIX[role]


def test_org_admin_sees_every_request_but_cannot_decide(client, world):
    team, pr = world
    assert client.get("/purchase-requests", headers=team.admin).json()["total"] == 1
    res = client.post(f"/purchase-requests/{pr['id']}/transitions", headers=team.admin,
                      json={"action": "reject", "comment": "x"})
    assert res.status_code == 403
