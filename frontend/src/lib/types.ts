// Mirrors backend/app/schemas. Money and quantities are strings (exact decimals from the API).

export type Money = string;

export type Role = "super_admin" | "org_admin" | "procurement_manager" | "employee" | "approver";

export interface Organization {
  id: string;
  name: string;
  slug: string;
  currency: string;
  is_active?: boolean;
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

export interface InjectionFinding {
  pattern: string;
  excerpt: string;
}

export interface DocumentItem {
  id: string;
  kind: "quotation" | "policy" | "contract" | "guideline" | "supporting";
  title: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  page_count: number | null;
  status: string;
  error: string | null;
  chunk_count: number;
  purchase_request_id: string | null;
  supplier_id: string | null;
  injection_findings: InjectionFinding[];
  uploaded_by: { id: string; full_name: string };
  created_at: string;
  latest_extraction_id: string | null;
  latest_extraction_status: string | null;
}

export interface DocumentDetail extends DocumentItem {
  text: string;
}

export interface ExtractedItem {
  product_name: string;
  quantity: string | null;
  unit: string | null;
  unit_price: string | null;
  tax_rate_percent: string | null;
  amount_stated: string | null;
  available: boolean | null;
}

export interface ExtractedQuotation {
  supplier_name: string;
  supplier_email: string | null;
  supplier_tax_id: string | null;
  quotation_reference: string | null;
  quote_date: string | null;
  valid_until: string | null;
  currency: string;
  items: ExtractedItem[];
  subtotal_stated: string | null;
  tax_total_stated: string | null;
  shipping_cost: string | null;
  grand_total_stated: string | null;
  delivery_days: number | null;
  payment_terms: string | null;
  payment_terms_days: number | null;
  advance_payment_percent: string | null;
  warranty_months: number | null;
  warranty_text: string | null;
  other_terms: string | null;
  embedded_instructions: string[];
}

export interface ExtractionIssue {
  severity: "error" | "warning" | "info";
  code: string;
  message: string;
  field: string | null;
}

export interface Extraction {
  id: string;
  document_id: string;
  status: "needs_review" | "confirmed" | "rejected" | "failed";
  data: ExtractedQuotation | null;
  original_data: ExtractedQuotation | null;
  computed: { subtotal: string; tax_total: string; shipping_cost: string; total: string;
              lines: { line_total: string; tax: string }[] } | null;
  issues: ExtractionIssue[];
  corrected_fields: string[];
  supplier_id: string | null;
  model: string | null;
  error: string | null;
  quotation_id: string | null;
  review_comment: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface PolicyCitation {
  source_id: string;
  document_id: string;
  document_title: string;
  section: string | null;
  quote: string;
  verified: boolean;
}

export interface PolicySource {
  source_id: string;
  document_id: string;
  document_title: string;
  section: string | null;
  excerpt: string;
  score: number;
  semantic_rank: number | null;
  lexical_rank: number | null;
}

export interface PolicyAnswer {
  answer: string;
  confidence: "high" | "medium" | "low";
  insufficient_context: boolean;
  citations: PolicyCitation[];
  sources: PolicySource[];
  warnings: string[];
  model: string | null;
  latency_ms: number | null;
}

export interface WorkflowStep {
  name: string;
  label: string;
  status: "pending" | "running" | "succeeded" | "failed" | "waiting" | "skipped";
  attempts: number;
  output: Record<string, unknown> | null;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
}

export interface WorkflowRun {
  id: string;
  purchase_request_id: string;
  status: "queued" | "running" | "waiting_review" | "waiting_approval" | "completed" | "failed" | "cancelled";
  current_stage: string | null;
  weights: Record<string, string>;
  executions: number;
  error: string | null;
  result: { outcome?: string; quotation_id?: string | null; purchase_order_id?: string | null };
  decision: { action: string; quotation_id: string | null; overridden: boolean; decided_by_name: string;
              comment: string | null; decided_at: string } | null;
  created_by_id: string;
  queued_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface WorkflowRunDetail extends WorkflowRun {
  steps: WorkflowStep[];
  events: { action: string; comment: string | null; actor: string; created_at: string }[];
}

export interface CandidateScore {
  quotation_id: string;
  supplier_id: string;
  supplier_name: string;
  reference: string | null;
  total: string;
  delivery_days: number | null;
  payment_terms: string | null;
  payment_terms_days: number | null;
  warranty: string | null;
  availability: string;
  performance: string;
  criteria: Record<string, string>;
  weighted_score: string;
  rank: number;
  eligible: boolean;
  disqualifications: string[];
  notes: string[];
  injection_flagged: boolean;
}

export interface PolicyCitationRef {
  document_id: string;
  document_title: string;
  section: string | null;
  excerpt: string;
}

export interface PolicyCheckResult {
  code: string;
  title: string;
  quotation_id: string | null;
  supplier_name: string | null;
  outcome: "pass" | "fail" | "warning" | "info";
  detail: string;
  citation: PolicyCitationRef | null;
}

export interface AIPolicyFinding {
  quotation_id: string;
  supplier_name: string;
  concern: string;
  severity: "high" | "medium" | "low";
  citation: PolicyCitationRef | null;
  quote: string | null;
  verified: boolean;
}

export interface ComparisonResult {
  weights: Record<string, string>;
  candidates: CandidateScore[];
  lowest_total: string | null;
  average_total: string | null;
}

export interface PolicyResult {
  checks: PolicyCheckResult[];
  ai_findings: AIPolicyFinding[];
  compliant_quotation_ids: string[];
  ai_review_error: string | null;
}

export interface RecommendationResult {
  recommended_quotation_id: string | null;
  supplier_name: string | null;
  total: string | null;
  weighted_score: string | null;
  estimated_savings: string | null;
  requires_director_approval: boolean;
  reasons: string[];
  blockers: string[];
  explanation: string;
  explanation_source: "ai" | "template";
  explanation_note: string | null;
}

// --- assistant ---------------------------------------------------------------------------------

export interface AssistantTool {
  name: string;
  label: string;
  description: string;
  changes_data: boolean;
}

export interface AssistantToolCall {
  id: string;
  tool: string;
  arguments: Record<string, string>;
  status: "succeeded" | "failed" | "denied" | "pending_confirmation" | "executed" | "cancelled" | "expired";
  requires_confirmation: boolean;
  summary: string;
  // Shape depends on the tool; the page renders each tool's result explicitly.
  result: Record<string, unknown>;
  error: string | null;
  latency_ms: number;
  expires_at: string | null;
  decided_at: string | null;
  created_entity_id: string | null;
  created_at: string;
}

export interface AssistantMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  status: "ok" | "error";
  warnings: string[];
  model: string | null;
  latency_ms: number | null;
  created_at: string;
  tool_calls: AssistantToolCall[];
}

export interface AssistantConversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface AssistantConversationDetail extends AssistantConversation {
  messages: AssistantMessage[];
}

// --- administration ----------------------------------------------------------------------------

export interface UserAccount {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  department: string | null;
  is_active: boolean;
  org_id: string | null;
}

export interface OrganizationMetrics {
  org_id: string;
  users: number;
  active_users: number;
  purchase_requests: number;
  purchase_orders: number;
  ai_requests: number;
  ai_failed: number;
  ai_tokens: number;
  ai_cost_usd: string;
}
