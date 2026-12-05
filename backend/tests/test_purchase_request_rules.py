"""Purchase request approval rules and role permissions."""
import pytest

from app.core.permissions import Role
from tests.helpers import create_pr, make_team, transition


@pytest.fixture
def team(make_org, make_user, auth):
    return make_team(make_org, make_user, auth, "acme")


def test_approval_requires_review_first(client, team):
    pr = create_pr(client, team.employee)
    transition(client, team.employee, pr["id"], "submit")
    transition(client, team.approver, pr["id"], "approve", expect=409)


def test_only_approvers_approve_and_employees_cannot(client, team):
    pr = create_pr(client, team.employee)
    transition(client, team.employee, pr["id"], "submit")
    transition(client, team.manager, pr["id"], "start_review")
    transition(client, team.employee, pr["id"], "approve", expect=403)
    transition(client, team.manager, pr["id"], "approve", expect=403)
    transition(client, team.admin, pr["id"], "approve", expect=403)
    transition(client, team.approver, pr["id"], "approve")


def test_no_self_approval_even_after_promotion(client, team):
    """An employee raises a request, is then promoted to Approver, and tries to approve it."""
    pr = create_pr(client, team.employee)
    transition(client, team.employee, pr["id"], "submit")
    transition(client, team.manager, pr["id"], "start_review")
    res = client.patch(f"/users/{team.users['employee'].id}", headers=team.admin,
                       json={"role": "approver"})
    assert res.status_code == 200
    # Same token: role is re-read from the DB, so they now hold pr:approve but are the requester
    transition(client, team.employee, pr["id"], "approve", expect=403)
    transition(client, team.employee, pr["id"], "reject", "mine", expect=403)
    transition(client, team.approver, pr["id"], "approve")


def test_reject_and_request_changes_need_comment(client, team):
    pr = create_pr(client, team.employee)
    transition(client, team.employee, pr["id"], "submit")
    transition(client, team.approver, pr["id"], "reject", expect=422)
    transition(client, team.manager, pr["id"], "request_changes", expect=422)

    back = transition(client, team.manager, pr["id"], "request_changes", "Split by vendor")
    assert back["status"] == "draft"
    assert back["events"][-1]["comment"] == "Split by vendor"
    # Requester can fix and resubmit
    transition(client, team.employee, pr["id"], "submit")
    rejected = transition(client, team.approver, pr["id"], "reject", "Not budgeted this quarter")
    assert rejected["status"] == "rejected"
    assert rejected["allowed_actions"] == []


def test_only_requester_edits_and_only_drafts(client, team):
    pr = create_pr(client, team.employee)
    patch = lambda h: client.patch(f"/purchase-requests/{pr['id']}", headers=h, json={"title": "Changed title"})  # noqa: E731
    assert patch(team.manager).status_code == 403
    assert patch(team.employee).status_code == 200
    transition(client, team.employee, pr["id"], "submit")
    assert patch(team.employee).status_code == 409


def test_cannot_submit_empty_request(client, team):
    pr = create_pr(client, team.employee, items=[])
    transition(client, team.employee, pr["id"], "submit", expect=422)


def test_employees_see_only_their_own_requests(client, team):
    mine = create_pr(client, team.employee)
    theirs = create_pr(client, team.employee2)
    listed = client.get("/purchase-requests", headers=team.employee).json()
    assert [p["id"] for p in listed["items"]] == [mine["id"]]
    assert client.get(f"/purchase-requests/{theirs['id']}", headers=team.employee).status_code == 404
    # Reviewers see everything in the org
    assert client.get("/purchase-requests", headers=team.manager).json()["total"] == 2


def test_numbers_are_sequential_per_org(client, team, make_org, make_user, auth):
    first = create_pr(client, team.employee)
    second = create_pr(client, team.employee)
    other_org = make_team(make_org, make_user, auth, "globex")
    other = create_pr(client, other_org.employee)
    assert first["number"].endswith("-0001")
    assert second["number"].endswith("-0002")
    assert other["number"].endswith("-0001")


@pytest.mark.parametrize("role,expected", [
    (Role.EMPLOYEE, 403), (Role.APPROVER, 200), (Role.PROCUREMENT_MANAGER, 200),
    (Role.ORG_ADMIN, 200),
])
def test_dashboard_access_by_role(client, team, role, expected):
    headers = {Role.EMPLOYEE: team.employee, Role.APPROVER: team.approver,
               Role.PROCUREMENT_MANAGER: team.manager, Role.ORG_ADMIN: team.admin}[role]
    assert client.get("/dashboard", headers=headers).status_code == expected
