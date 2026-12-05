"""Status enums. Stored as plain strings (validated in Python) so adding a state is a code change,
not a database enum migration."""
from enum import StrEnum


class SupplierStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    BLOCKED = "blocked"  # e.g. failed compliance; never recommended


class Priority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class PRStatus(StrEnum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    UNDER_REVIEW = "under_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    ORDERED = "ordered"      # a purchase order has been issued for it
    CANCELLED = "cancelled"


class QuotationStatus(StrEnum):
    RECEIVED = "received"
    ACCEPTED = "accepted"    # chosen for a purchase order
    REJECTED = "rejected"
    EXPIRED = "expired"


class QuotationSource(StrEnum):
    MANUAL = "manual"
    DOCUMENT = "document"    # extracted by the AI document agent, then human-verified


class POStatus(StrEnum):
    PENDING_APPROVAL = "pending_approval"
    ISSUED = "issued"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class EntityType(StrEnum):
    PURCHASE_REQUEST = "purchase_request"
    PURCHASE_ORDER = "purchase_order"
    QUOTATION = "quotation"
    WORKFLOW = "workflow"
    EXTRACTION = "extraction"


class DocumentKind(StrEnum):
    QUOTATION = "quotation"
    POLICY = "policy"
    CONTRACT = "contract"
    GUIDELINE = "guideline"
    SUPPORTING = "supporting"  # attached to a purchase request (specs, drawings as text)


KNOWLEDGE_KINDS = {DocumentKind.POLICY, DocumentKind.CONTRACT, DocumentKind.GUIDELINE}


class ExtractionStatus(StrEnum):
    NEEDS_REVIEW = "needs_review"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    FAILED = "failed"
