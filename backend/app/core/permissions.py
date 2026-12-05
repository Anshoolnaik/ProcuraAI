"""Role-based access control.

Endpoints never check role names directly; they ask for a *permission*. The mapping below is the
single source of truth for what each role may do, which keeps separation of duties explicit:
e.g. an Organization Admin manages users and settings but cannot approve purchases, and the
person who reviews a request (Procurement Manager) is not the one who approves it (Approver).
"""
from enum import StrEnum


class Role(StrEnum):
    SUPER_ADMIN = "super_admin"
    ORG_ADMIN = "org_admin"
    PROCUREMENT_MANAGER = "procurement_manager"
    EMPLOYEE = "employee"
    APPROVER = "approver"


class Permission(StrEnum):
    # Platform
    ORG_MANAGE = "org:manage"                # create/list organizations (platform level)
    PLATFORM_METRICS = "platform:metrics"    # aggregated, content-free usage across tenants
    # Users
    USER_MANAGE = "user:manage"
    # Purchase requests
    PR_CREATE = "pr:create"
    PR_READ_OWN = "pr:read_own"
    PR_READ_ALL = "pr:read_all"
    PR_REVIEW = "pr:review"                  # move submitted -> under review, request changes
    PR_APPROVE = "pr:approve"                # final approve / reject
    # Suppliers & quotations
    SUPPLIER_READ = "supplier:read"
    SUPPLIER_MANAGE = "supplier:manage"
    QUOTATION_READ = "quotation:read"        # supplier prices are commercially sensitive
    QUOTATION_MANAGE = "quotation:manage"
    # Documents, knowledge base, AI
    DOCUMENT_UPLOAD = "document:upload"
    KB_MANAGE = "kb:manage"
    KB_QUERY = "kb:query"
    WORKFLOW_RUN = "workflow:run"
    WORKFLOW_APPROVE = "workflow:approve"    # accept/reject an AI recommendation (human-in-the-loop)
    AI_USAGE_READ = "ai_usage:read"
    # Purchase orders
    PO_READ = "po:read"
    PO_CREATE = "po:create"                  # prepare a draft PO
    PO_APPROVE = "po:approve"                # issue the final PO
    # Misc
    DASHBOARD_READ = "dashboard:read"
    SETTINGS_MANAGE = "settings:manage"


P = Permission

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.SUPER_ADMIN: frozenset({P.ORG_MANAGE, P.PLATFORM_METRICS, P.USER_MANAGE}),
    Role.ORG_ADMIN: frozenset({
        P.USER_MANAGE, P.SETTINGS_MANAGE, P.DASHBOARD_READ, P.AI_USAGE_READ,
        P.PR_READ_ALL, P.SUPPLIER_READ, P.SUPPLIER_MANAGE, P.QUOTATION_READ, P.KB_MANAGE, P.KB_QUERY,
        P.DOCUMENT_UPLOAD, P.PO_READ,
    }),
    Role.PROCUREMENT_MANAGER: frozenset({
        P.DASHBOARD_READ, P.AI_USAGE_READ,
        P.PR_CREATE, P.PR_READ_OWN, P.PR_READ_ALL, P.PR_REVIEW,
        P.SUPPLIER_READ, P.SUPPLIER_MANAGE, P.QUOTATION_READ, P.QUOTATION_MANAGE,
        P.DOCUMENT_UPLOAD, P.KB_MANAGE, P.KB_QUERY, P.WORKFLOW_RUN,
        P.PO_READ, P.PO_CREATE,
    }),
    Role.EMPLOYEE: frozenset({
        P.PR_CREATE, P.PR_READ_OWN, P.SUPPLIER_READ, P.DOCUMENT_UPLOAD, P.KB_QUERY,
    }),
    Role.APPROVER: frozenset({
        P.DASHBOARD_READ, P.PR_READ_OWN, P.PR_READ_ALL, P.PR_APPROVE,
        P.SUPPLIER_READ, P.QUOTATION_READ, P.KB_QUERY, P.WORKFLOW_APPROVE, P.PO_READ, P.PO_APPROVE,
    }),
}


def has_permission(role: Role | str, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS.get(Role(role), frozenset())
