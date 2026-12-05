// Status stamps: the visual signature of the app. Ink colour encodes meaning consistently:
// green = done/approved, red = rejected/blocked, amber = waiting on someone, blue = in motion,
// grey = inert.

type Ink = "green" | "red" | "amber" | "blue" | "grey";

const INK_CLASS: Record<Ink, string> = {
  green: "text-stamp-green",
  red: "text-stamp-red",
  amber: "text-stamp-amber",
  blue: "text-stamp-blue",
  grey: "text-stamp-grey",
};

const STATUS: Record<string, [string, Ink]> = {
  // purchase requests
  draft: ["Draft", "grey"],
  submitted: ["Submitted", "amber"],
  under_review: ["Under review", "amber"],
  approved: ["Approved", "green"],
  rejected: ["Rejected", "red"],
  ordered: ["Ordered", "blue"],
  cancelled: ["Cancelled", "grey"],
  // purchase orders
  pending_approval: ["Awaiting approval", "amber"],
  issued: ["Issued", "blue"],
  delivered: ["Delivered", "green"],
  // quotations
  received: ["Received", "blue"],
  accepted: ["Accepted", "green"],
  expired: ["Expired", "grey"],
  // extractions
  needs_review: ["Needs review", "amber"],
  confirmed: ["Confirmed", "green"],
  failed: ["Failed", "red"],
  // workflow runs and stages
  queued: ["Queued", "grey"],
  running: ["Running", "blue"],
  waiting_review: ["Needs review", "amber"],
  waiting_approval: ["Awaiting decision", "amber"],
  completed: ["Completed", "green"],
  pending: ["Pending", "grey"],
  succeeded: ["Done", "green"],
  waiting: ["Waiting", "amber"],
  skipped: ["Skipped", "grey"],
  // assistant tool calls
  denied: ["Not permitted", "red"],
  pending_confirmation: ["Needs your confirmation", "amber"],
  executed: ["Created", "green"],
  // suppliers
  active: ["Active", "green"],
  inactive: ["Inactive", "grey"],
  blocked: ["Blocked", "red"],
};

export function Stamp({ status, large = false, animate = false }: {
  status: string; large?: boolean; animate?: boolean;
}) {
  const [label, ink] = STATUS[status] ?? [status.replace(/_/g, " "), "grey" as Ink];
  return (
    <span className={`stamp ${large ? "stamp-lg" : ""} ${animate ? "stamp-in" : ""} ${INK_CLASS[ink]}`}>
      {label}
    </span>
  );
}

const PRIORITY: Record<string, string> = {
  low: "text-graphite",
  medium: "text-ink",
  high: "text-stamp-amber",
  urgent: "text-stamp-red font-semibold",
};

export function PriorityLabel({ priority }: { priority: string }) {
  return (
    <span className={`text-[12px] uppercase tracking-wider ${PRIORITY[priority] ?? ""}`}>
      {priority === "urgent" ? "▲ " : ""}
      {priority}
    </span>
  );
}
