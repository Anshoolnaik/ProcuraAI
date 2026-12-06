"""Authentication, role permissions and organization isolation for user management."""
from app.core.permissions import ROLE_PERMISSIONS, Permission, Role, has_permission


# --- Authentication -------------------------------------------------------------------------

def test_login_success_and_me(client, make_org, make_user, auth):
    org = make_org("acme")
    user = make_user(Role.EMPLOYEE, org)
    res = client.get("/auth/me", headers=auth(user))
    assert res.status_code == 200
    body = res.json()
    assert body["email"] == user.email
    assert body["organization"]["slug"] == "acme"
    assert Permission.PR_CREATE in body["permissions"]
    assert Permission.PR_APPROVE not in body["permissions"]


def test_login_wrong_password_and_unknown_email_look_identical(client, make_org, make_user):
    user = make_user(Role.EMPLOYEE, make_org())
    wrong = client.post("/auth/login", json={"email": user.email, "password": "nope"})
    unknown = client.post("/auth/login", json={"email": "ghost@x.example.com", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_requests_without_or_with_bad_token_are_rejected(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_deactivated_user_token_stops_working_immediately(client, db, make_org, make_user, auth):
    user = make_user(Role.EMPLOYEE, make_org())
    headers = auth(user)
    user.is_active = False
    db.commit()
    assert client.get("/auth/me", headers=headers).status_code == 401


# --- Role permission matrix -----------------------------------------------------------------

def test_separation_of_duties_in_permission_matrix():
    # Employees request, but never approve or manage.
    assert has_permission(Role.EMPLOYEE, Permission.PR_CREATE)
    assert not has_permission(Role.EMPLOYEE, Permission.PR_APPROVE)
    assert not has_permission(Role.EMPLOYEE, Permission.PR_READ_ALL)
    # Org admins manage the org but cannot approve spend or accept AI recommendations.
    assert not has_permission(Role.ORG_ADMIN, Permission.PR_APPROVE)
    assert not has_permission(Role.ORG_ADMIN, Permission.WORKFLOW_APPROVE)
    # Procurement managers prepare POs and run AI workflows, approvers sign them off.
    assert has_permission(Role.PROCUREMENT_MANAGER, Permission.PO_CREATE)
    assert not has_permission(Role.PROCUREMENT_MANAGER, Permission.PO_APPROVE)
    assert has_permission(Role.APPROVER, Permission.PO_APPROVE)
    assert not has_permission(Role.APPROVER, Permission.PO_CREATE)
    # Super admin is platform-only: no tenant business permissions.
    assert ROLE_PERMISSIONS[Role.SUPER_ADMIN] == {
        Permission.ORG_MANAGE, Permission.PLATFORM_METRICS, Permission.USER_MANAGE,
    }


def test_only_super_admin_can_manage_organizations(client, make_org, make_user, auth):
    org = make_org()
    for role in (Role.ORG_ADMIN, Role.PROCUREMENT_MANAGER, Role.EMPLOYEE, Role.APPROVER):
        headers = auth(make_user(role, org))
        assert client.get("/organizations", headers=headers).status_code == 403
    sa = auth(make_user(Role.SUPER_ADMIN, None))
    res = client.post("/organizations", headers=sa, json={"name": "Beta", "slug": "beta"})
    assert res.status_code == 201
    assert {o["slug"] for o in client.get("/organizations", headers=sa).json()} == {"acme", "beta"}


def test_non_admins_cannot_manage_users(client, make_org, make_user, auth):
    org = make_org()
    for role in (Role.PROCUREMENT_MANAGER, Role.EMPLOYEE, Role.APPROVER):
        headers = auth(make_user(role, org))
        assert client.get("/users", headers=headers).status_code == 403


# --- Organization isolation -----------------------------------------------------------------

def test_org_admin_sees_only_own_org_users(client, make_org, make_user, auth):
    acme, globex = make_org("acme"), make_org("globex")
    admin = make_user(Role.ORG_ADMIN, acme)
    make_user(Role.EMPLOYEE, acme)
    make_user(Role.EMPLOYEE, globex)
    # Even passing another org's id as a filter must not widen the scope.
    res = client.get("/users", headers=auth(admin), params={"org_id": str(globex.id)})
    assert res.status_code == 200
    assert {u["org_id"] for u in res.json()} == {str(acme.id)}


def test_org_admin_creates_users_only_in_own_org(client, make_org, make_user, auth):
    acme, globex = make_org("acme"), make_org("globex")
    headers = auth(make_user(Role.ORG_ADMIN, acme))
    res = client.post("/users", headers=headers, json={
        "email": "new@acme.example.com", "full_name": "New Person", "password": "longpassword",
        "role": "employee", "org_id": str(globex.id),
    })
    assert res.status_code == 201
    assert res.json()["org_id"] == str(acme.id)


def test_org_admin_cannot_touch_other_org_user(client, make_org, make_user, auth):
    acme, globex = make_org("acme"), make_org("globex")
    headers = auth(make_user(Role.ORG_ADMIN, acme))
    victim = make_user(Role.EMPLOYEE, globex)
    res = client.patch(f"/users/{victim.id}", headers=headers, json={"is_active": False})
    assert res.status_code == 404  # not 403: don't reveal that the user exists


def test_privilege_escalation_to_super_admin_is_blocked(client, make_org, make_user, auth):
    org = make_org()
    admin = make_user(Role.ORG_ADMIN, org)
    headers = auth(admin)
    employee = make_user(Role.EMPLOYEE, org)
    assert client.patch(
        f"/users/{employee.id}", headers=headers, json={"role": "super_admin"}
    ).status_code == 403
    assert client.post("/users", headers=headers, json={
        "email": "evil@x.example.com", "full_name": "Evil", "password": "longpassword",
        "role": "super_admin",
    }).status_code == 403
    # And an admin cannot demote or deactivate themselves (lockout protection).
    assert client.patch(
        f"/users/{admin.id}", headers=headers, json={"role": "employee"}
    ).status_code == 400


def test_super_admin_has_no_tenant_context(make_user):
    """Tenant endpoints use deps.tenant(), which rejects users without an organization."""
    import pytest
    from fastapi import HTTPException

    from app.api.deps import tenant

    sa = make_user(Role.SUPER_ADMIN, None)
    with pytest.raises(HTTPException) as exc:
        tenant(Permission.USER_MANAGE)(sa)
    assert exc.value.status_code == 403


def test_admin_password_reset(client, make_org, make_user, auth):
    org = make_org()
    headers = auth(make_user(Role.ORG_ADMIN, org))
    employee = make_user(Role.EMPLOYEE, org)
    res = client.patch(f"/users/{employee.id}", headers=headers, json={"password": "short"})
    assert res.status_code == 422
    res = client.patch(f"/users/{employee.id}", headers=headers, json={"password": "BrandNew#2026"})
    assert res.status_code == 200 and "password" not in res.json()
    ok = client.post("/auth/login", json={"email": employee.email, "password": "BrandNew#2026"})
    assert ok.status_code == 200


def test_platform_metrics_and_org_deactivation(client, make_org, make_user, auth):
    acme, globex = make_org("acme"), make_org("globex")
    root = auth(make_user(Role.SUPER_ADMIN, None))
    employee = make_user(Role.EMPLOYEE, acme)
    employee_headers = auth(employee)
    make_user(Role.ORG_ADMIN, globex)

    metrics = {m["org_id"]: m for m in client.get("/organizations/metrics", headers=root).json()}
    assert metrics[str(acme.id)]["users"] == 1 and metrics[str(globex.id)]["users"] == 1
    assert set(metrics[str(acme.id)]) == {"org_id", "users", "active_users", "purchase_requests",
                                          "purchase_orders", "ai_requests", "ai_failed",
                                          "ai_tokens", "ai_cost_usd"}  # counts only, no content
    org_admin = auth(make_user(Role.ORG_ADMIN, acme, email="admin2@acme.example.com"))
    assert client.get("/organizations/metrics", headers=org_admin).status_code == 403
    assert client.patch(f"/organizations/{acme.id}", headers=org_admin,
                        json={"is_active": False}).status_code == 403

    res = client.patch(f"/organizations/{acme.id}", headers=root, json={"is_active": False})
    assert res.status_code == 200 and res.json()["is_active"] is False
    assert client.get("/auth/me", headers=employee_headers).status_code == 401
