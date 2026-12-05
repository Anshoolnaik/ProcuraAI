"""Import every model so Base.metadata is complete (used by Alembic and tests)."""
from app.models.ai_request import AIRequest
from app.models.approval import ApprovalEvent
from app.models.assistant import AssistantConversation, AssistantMessage, ToolCall
from app.models.document import Document, DocumentChunk, Extraction
from app.models.organization import Organization
from app.models.purchase_order import PurchaseOrder
from app.models.purchase_request import PurchaseRequest, PurchaseRequestItem
from app.models.quotation import Quotation, QuotationItem
from app.models.supplier import Supplier, SupplierProduct
from app.models.user import User
from app.models.workflow import WorkflowRun, WorkflowStep

__all__ = [
    "AIRequest", "ApprovalEvent", "AssistantConversation", "AssistantMessage", "ToolCall", "Document", "DocumentChunk", "Extraction", "Organization", "PurchaseOrder", "PurchaseRequest", "PurchaseRequestItem",
    "Quotation", "QuotationItem", "Supplier", "SupplierProduct", "User", "WorkflowRun",
    "WorkflowStep",
]
