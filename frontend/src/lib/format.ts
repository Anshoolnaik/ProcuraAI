// Display formatting only. Money arrives as exact decimal strings and is never used for arithmetic
// here; all calculations happen on the server.

const inrFormatter = new Intl.NumberFormat("en-IN", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const inrCompact = new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 });

export function money(value: string | null | undefined, currency = "INR"): string {
  if (value === null || value === undefined || value === "") return "—";
  const symbol = currency === "INR" ? "₹" : `${currency} `;
  return `${symbol}${inrFormatter.format(Number(value))}`;
}

export function moneyShort(value: string | number): string {
  return `₹${inrCompact.format(Number(value))}`;
}

export function qty(value: string): string {
  return Number(value).toLocaleString("en-IN", { maximumFractionDigits: 3 });
}

export function date(value: string | null | undefined): string {
  if (!value) return "—";
  return new Date(value).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export function dateTime(value: string | null | undefined): string {
  if (!value) return "—";
  return new Date(value).toLocaleString("en-IN", {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  });
}

export function percent(fraction: string | number): string {
  return `${Math.round(Number(fraction) * 100)}%`;
}

export function humanize(value: string): string {
  const s = value.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export const ROLE_LABELS: Record<string, string> = {
  super_admin: "Super Admin",
  org_admin: "Organization Admin",
  procurement_manager: "Procurement Manager",
  employee: "Employee",
  approver: "Approver",
};

// Audit-trail verbs, as a person would say them.
export const ACTION_LABELS: Record<string, string> = {
  submit: "Submitted",
  start_review: "Started review",
  request_changes: "Requested changes",
  approve: "Approved",
  reject: "Rejected",
  cancel: "Cancelled",
  ordered: "Purchase order issued",
  created: "Prepared purchase order",
  approved: "Approved and issued",
  rejected: "Rejected",
  delivered: "Marked delivered",
};
