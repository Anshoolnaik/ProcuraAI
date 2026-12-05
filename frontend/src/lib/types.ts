// Mirrors backend/app/schemas. Money and quantities are strings (exact decimals from the API).

export type Money = string;

export type Role = "super_admin" | "org_admin" | "procurement_manager" | "employee" | "approver";

export interface Organization {
  id: string;
  name: string;
  slug: string;
  currency: string;
}

export interface Me {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  department: string | null;
  org_id: string | null;
  organization: Organization | null;
  permissions: string[];
}

export interface Page<T> {
  items: T[];
  total: number;
}

export interface UserBrief {
  id: string;
  full_name: string;
  email: string;
}

export type PRStatus =
  | "draft" | "submitted" | "under_review" | "approved" | "rejected" | "ordered" | "cancelled";
export type Priority = "low" | "medium" | "high" | "urgent";

export interface PurchaseRequest {
  id: string;
  number: string;
  title: string;
  description: string | null;
  department: string;
  priority: Priority;
  status: PRStatus;
  estimated_budget: Money;
  currency: string;
  expected_delivery_date: string | null;
  requester: UserBrief;
  submitted_at: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface PRItem {
  id: string;
  name: string;
  description: string | null;
  quantity: string;
  unit: string;
  estimated_unit_price: Money | null;
}

export interface ApprovalEvent {
  id: string;
  action: string;
  from_status: string | null;
  to_status: string | null;
  comment: string | null;
  actor: UserBrief;
  created_at: string;
}

export interface PurchaseRequestDetail extends PurchaseRequest {
  items: PRItem[];
  events: ApprovalEvent[];
  allowed_actions: string[];
}

export type SupplierStatus = "active" | "inactive" | "blocked";

export interface Supplier {
  id: string;
  name: string;
  contact_name: string | null;
  email: string | null;
  phone: string | null;
  address: string | null;
  tax_id: string | null;
  categories: string[];
  payment_terms: string | null;
  payment_terms_days: number | null;
  status: SupplierStatus;
  rating: string;
  notes: string | null;
  on_time_delivery_rate: string;
  avg_delivery_delay_days: string;
  completed_orders: number;
  created_at: string;
}

export interface SupplierProduct {
  id: string;
  name: string;
  sku: string | null;
  category: string | null;
  unit: string;
  unit_price: Money;
  lead_time_days: number | null;
  in_stock: boolean;
}

export interface SupplierDetail extends Supplier {
  products: SupplierProduct[];
}

export interface SupplierComparison {
  suppliers: {
    supplier: Supplier;
    quotation_count: number;
    accepted_quotation_count: number;
    avg_quoted_delivery_days: string | null;
    total_spend: Money;
  }[];
  best: Record<string, string | null>;
}

export type QuotationStatus = "received" | "accepted" | "rejected" | "expired";

export interface Quotation {
  id: string;
  supplier: { id: string; name: string; status: SupplierStatus };
  purchase_request_id: string | null;
  reference: string | null;
  quote_date: string | null;
  valid_until: string | null;
  currency: string;
  subtotal: Money;
  tax_total: Money;
  shipping_cost: Money;
  total: Money;
  delivery_days: number | null;
  payment_terms: string | null;
  payment_terms_days: number | null;
  warranty: string | null;
  status: QuotationStatus;
  source: "manual" | "document";
  created_at: string;
}

export type POStatus = "pending_approval" | "issued" | "delivered" | "cancelled";

export interface PurchaseOrder {
  id: string;
  number: string;
  status: POStatus;
  purchase_request: { id: string; number: string; title: string; department: string };
  supplier: { id: string; name: string; status: SupplierStatus };
  quotation_id: string;
  currency: string;
  subtotal: Money;
  tax_total: Money;
  shipping_cost: Money;
  total: Money;
  expected_delivery_date: string | null;
  delivered_on: string | null;
  issued_at: string | null;
  created_at: string;
}

export interface SnapshotItem {
  product_name: string;
  quantity: string;
  unit: string;
  unit_price: Money;
  tax_rate: string;
  line_total: Money;
}

export interface PurchaseOrderDetail extends PurchaseOrder {
  quotation_snapshot: {
    reference: string | null;
    supplier: { id: string; name: string; email: string | null };
    quote_date: string | null;
    valid_until: string | null;
    items: SnapshotItem[];
    subtotal: Money;
    tax_total: Money;
    shipping_cost: Money;
    total: Money;
    delivery_days: number | null;
    payment_terms: string | null;
    warranty: string | null;
    terms_conditions: string | null;
  };
  policy_references: { title?: string; excerpt?: string; document_id?: string }[];
  notes: string | null;
  created_by_id: string;
  approved_by_id: string | null;
  events: ApprovalEvent[];
}

export interface Dashboard {
  total_purchase_requests: number;
  active_suppliers: number;
  pending_approvals: number;
  pending_request_approvals: number;
  pending_po_approvals: number;
  approved_purchase_orders: number;
  total_procurement_spend: Money;
  estimated_savings: Money;
  requests_by_status: Partial<Record<PRStatus, number>>;
  monthly_spend: { month: string; total: Money }[];
  top_suppliers: { id: string; name: string; spend: Money }[];
  ai_requests: number;
  ai_failed_requests: number;
  ai_total_tokens: number;
  ai_estimated_cost_usd: string;
  ai_avg_latency_ms: number | null;
  as_of: string;
}

export interface AIUsageTotals {
  requests: number;
  successful: number;
  failed: number;
  success_rate: number | null;
  fallback_used: number;
  retries: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost_usd: string;
  avg_latency_ms: number | null;
  p95_latency_ms: number | null;
}

export interface AIUsageGroup {
  key: string;
  requests: number;
  failed: number;
  total_tokens: number;
  estimated_cost_usd: string;
  avg_latency_ms: number | null;
}

export interface AIUsageRow {
  id: string;
  created_at: string;
  operation: string;
  model: string;
  status: "success" | "failed";
  fallback_used: boolean;
  attempts: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: string;
  latency_ms: number;
  error_type: string | null;
  workflow_run_id: string | null;
}

export interface AIUsage {
  days: number;
  totals: AIUsageTotals;
  by_operation: AIUsageGroup[];
  by_model: AIUsageGroup[];
  errors: { error_type: string; count: number }[];
  daily: { day: string; requests: number; total_tokens: number; estimated_cost_usd: string }[];
  recent: AIUsageRow[];
}

export interface AIHealthCheck {
  output: { status: string; message: string };
  model: string;
  fallback_used: boolean;
  attempts: number;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
}
