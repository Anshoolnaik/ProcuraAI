"""Request/response schemas for suppliers, purchase requests, quotations and purchase orders.

Money is Decimal end to end and serialised as a string in JSON, so no precision is lost between
the database and the browser."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.enums import (
    POStatus, Priority, PRStatus, QuotationSource, QuotationStatus, SupplierStatus,
)

T = TypeVar("T")
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int


# --- Suppliers ------------------------------------------------------------------------------

class SupplierProductIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    sku: str | None = Field(default=None, max_length=80)
    category: str | None = Field(default=None, max_length=100)
    unit: str = Field(default="unit", max_length=30)
    unit_price: Money
    lead_time_days: int | None = Field(default=None, ge=0, le=365)
    in_stock: bool = True


class SupplierProductOut(ORM, SupplierProductIn):
    id: uuid.UUID


class SupplierBase(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    contact_name: str | None = Field(default=None, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=1000)
    tax_id: str | None = Field(default=None, max_length=50)
    categories: list[str] = Field(default_factory=list, max_length=20)
    payment_terms: str | None = Field(default=None, max_length=100)
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    status: SupplierStatus = SupplierStatus.ACTIVE
    rating: Decimal = Field(default=Decimal("3.00"), ge=0, le=5, decimal_places=2)
    notes: str | None = Field(default=None, max_length=5000)


class SupplierCreate(SupplierBase):
    products: list[SupplierProductIn] = Field(default_factory=list, max_length=200)


class SupplierUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    contact_name: str | None = Field(default=None, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=1000)
    tax_id: str | None = Field(default=None, max_length=50)
    categories: list[str] | None = Field(default=None, max_length=20)
    payment_terms: str | None = Field(default=None, max_length=100)
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    status: SupplierStatus | None = None
    rating: Decimal | None = Field(default=None, ge=0, le=5, decimal_places=2)
    notes: str | None = Field(default=None, max_length=5000)
    products: list[SupplierProductIn] | None = Field(default=None, max_length=200)


class SupplierOut(ORM, SupplierBase):
    id: uuid.UUID
    on_time_delivery_rate: Decimal
    avg_delivery_delay_days: Decimal
    completed_orders: int
    created_at: datetime


class SupplierDetail(SupplierOut):
    products: list[SupplierProductOut]


class SupplierComparisonRow(BaseModel):
    supplier: SupplierOut
    quotation_count: int
    accepted_quotation_count: int
    avg_quoted_delivery_days: Decimal | None
    total_spend: Decimal


class SupplierComparison(BaseModel):
    suppliers: list[SupplierComparisonRow]
    best: dict[str, uuid.UUID | None]  # metric -> supplier id that is best on it


# --- Purchase requests ----------------------------------------------------------------------

class PRItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=3)
    unit: str = Field(default="unit", max_length=30)
    estimated_unit_price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)


class PRItemOut(ORM, PRItemIn):
    id: uuid.UUID


class PRCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    department: str = Field(min_length=2, max_length=100)
    priority: Priority = Priority.MEDIUM
    estimated_budget: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    expected_delivery_date: date | None = None
    items: list[PRItemIn] = Field(default_factory=list, max_length=100)


class PRUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    department: str | None = Field(default=None, min_length=2, max_length=100)
    priority: Priority | None = None
    estimated_budget: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    expected_delivery_date: date | None = None
    items: list[PRItemIn] | None = Field(default=None, max_length=100)


class UserBrief(ORM):
    id: uuid.UUID
    full_name: str
    email: str


class PROut(ORM):
    id: uuid.UUID
    number: str
    title: str
    description: str | None
    department: str
    priority: Priority
    status: PRStatus
    estimated_budget: Decimal
    currency: str
    expected_delivery_date: date | None
    requester: UserBrief
    submitted_at: datetime | None
    decided_at: datetime | None
    created_at: datetime


class ApprovalEventOut(ORM):
    id: uuid.UUID
    action: str
    from_status: str | None
    to_status: str | None
    comment: str | None
    actor: UserBrief
    created_at: datetime


class PRDetail(PROut):
    items: list[PRItemOut]
    events: list[ApprovalEventOut] = []
    allowed_actions: list[str] = []


class PRTransitionIn(BaseModel):
    action: str = Field(min_length=1, max_length=40)
    comment: str | None = Field(default=None, max_length=2000)


# --- Quotations -----------------------------------------------------------------------------

class QuotationItemIn(BaseModel):
    product_name: str = Field(min_length=1, max_length=200)
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=3)
    unit: str = Field(default="unit", max_length=30)
    unit_price: Money
    tax_rate: Decimal = Field(default=Decimal("0"), ge=0, le=1, decimal_places=4)
    available: bool = True
    notes: str | None = Field(default=None, max_length=1000)


class QuotationItemOut(ORM, QuotationItemIn):
    id: uuid.UUID
    line_total: Decimal


class QuotationCreate(BaseModel):
    supplier_id: uuid.UUID
    purchase_request_id: uuid.UUID | None = None
    reference: str | None = Field(default=None, max_length=80)
    quote_date: date | None = None
    valid_until: date | None = None
    currency: str = Field(default="INR", min_length=3, max_length=3)
    shipping_cost: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    delivery_days: int | None = Field(default=None, ge=0, le=365)
    payment_terms: str | None = Field(default=None, max_length=100)
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    warranty: str | None = Field(default=None, max_length=200)
    terms_conditions: str | None = Field(default=None, max_length=10000)
    items: list[QuotationItemIn] = Field(min_length=1, max_length=200)
    # Deliberately no subtotal/tax/total fields: totals are always computed by the server.


class QuotationUpdate(BaseModel):
    reference: str | None = Field(default=None, max_length=80)
    quote_date: date | None = None
    valid_until: date | None = None
    shipping_cost: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    delivery_days: int | None = Field(default=None, ge=0, le=365)
    payment_terms: str | None = Field(default=None, max_length=100)
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    warranty: str | None = Field(default=None, max_length=200)
    terms_conditions: str | None = Field(default=None, max_length=10000)
    items: list[QuotationItemIn] | None = Field(default=None, min_length=1, max_length=200)


class SupplierBrief(ORM):
    id: uuid.UUID
    name: str
    status: SupplierStatus


class QuotationOut(ORM):
    id: uuid.UUID
    supplier: SupplierBrief
    purchase_request_id: uuid.UUID | None
    reference: str | None
    quote_date: date | None
    valid_until: date | None
    currency: str
    subtotal: Decimal
    tax_total: Decimal
    shipping_cost: Decimal
    total: Decimal
    delivery_days: int | None
    payment_terms: str | None
    payment_terms_days: int | None
    warranty: str | None
    status: QuotationStatus
    source: QuotationSource
    created_at: datetime


class QuotationDetail(QuotationOut):
    terms_conditions: str | None
    items: list[QuotationItemOut]


# --- Purchase orders ------------------------------------------------------------------------

class POCreate(BaseModel):
    purchase_request_id: uuid.UUID
    quotation_id: uuid.UUID
    notes: str | None = Field(default=None, max_length=1000)
    expected_delivery_date: date | None = None


class PODecisionIn(BaseModel):
    comment: str | None = Field(default=None, max_length=2000)


class PODeliveryIn(BaseModel):
    delivered_on: date


class PROutBrief(ORM):
    id: uuid.UUID
    number: str
    title: str
    department: str


class POOut(ORM):
    id: uuid.UUID
    number: str
    status: POStatus
    purchase_request: PROutBrief
    supplier: SupplierBrief
    quotation_id: uuid.UUID
    currency: str
    subtotal: Decimal
    tax_total: Decimal
    shipping_cost: Decimal
    total: Decimal
    expected_delivery_date: date | None
    delivered_on: date | None
    issued_at: datetime | None
    created_at: datetime


class PODetail(POOut):
    quotation_snapshot: dict
    policy_references: list[dict]
    notes: str | None
    created_by_id: uuid.UUID
    approved_by_id: uuid.UUID | None
    events: list[ApprovalEventOut] = []
