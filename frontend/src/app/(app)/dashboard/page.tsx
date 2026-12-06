"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import useSWR from "swr";
import { SessionGate, useSession } from "@/components/session";
import { PriorityLabel, Stamp } from "@/components/stamp";
import { ButtonLink, Empty, Loading, PageHeader, Sheet } from "@/components/ui";
import { api, fetcher, qs } from "@/lib/api";
import { count, date, duration, humanize, money, moneyShort, usd } from "@/lib/format";
import type { Dashboard, Me, Page, PurchaseOrder, PurchaseRequest } from "@/lib/types";

type Task = { key: string; href: string; ref: string; title: string; note: string; status: string; priority?: string };

/** What each role needs to act on, built from ordinary list endpoints. */
function useWaitingOnYou(me: Me, can: (p: string) => boolean) {
  const queries: { key: string; path: string | null; kind: "pr" | "po"; note: string }[] = [
    { key: "approve", kind: "pr", note: "Ready for your decision",
      path: can("pr:approve") ? `/purchase-requests${qs({ status: "under_review", limit: 8 })}` : null },
    { key: "po-approve", kind: "po", note: "Purchase order to approve",
      path: can("po:approve") ? `/purchase-orders${qs({ status: "pending_approval", limit: 8 })}` : null },
    { key: "review", kind: "pr", note: "Submitted, needs review",
      path: can("pr:review") ? `/purchase-requests${qs({ status: "submitted", limit: 8 })}` : null },
    { key: "order", kind: "pr", note: "Approved, needs a purchase order",
      path: can("po:create") ? `/purchase-requests${qs({ status: "approved", limit: 8 })}` : null },
    { key: "deliver", kind: "po", note: "Issued, awaiting delivery",
      path: can("po:create") ? `/purchase-orders${qs({ status: "issued", limit: 8 })}` : null },
    { key: "mine", kind: "pr", note: "Your draft",
      path: me.role === "employee" ? `/purchase-requests${qs({ mine: true, status: "draft", limit: 8 })}` : null },
  ];
  const active = queries.filter((q) => q.path);
  // One SWR entry fetches every queue this role has, in parallel.
  const { data, isLoading } = useSWR(
    ["waiting-on-you", ...active.map((q) => q.path)],
    () => Promise.all(active.map((q) => api<Page<PurchaseRequest | PurchaseOrder>>(q.path!))),
  );
  const loading = isLoading;
  const tasks: Task[] = [];
  (data ?? []).forEach((page, i) => {
    const q = active[i];
    for (const item of page.items) {
      if (q.kind === "pr") {
        const pr = item as PurchaseRequest;
        tasks.push({ key: `${q.key}-${pr.id}`, href: `/purchase-requests/${pr.id}`, ref: pr.number,
          title: pr.title, note: q.note, status: pr.status, priority: pr.priority });
      } else {
        const po = item as PurchaseOrder;
        tasks.push({ key: `${q.key}-${po.id}`, href: `/purchase-orders/${po.id}`, ref: po.number,
          title: `${po.supplier.name} · ${money(po.total)}`, note: q.note, status: po.status });
      }
    }
  });
  return { tasks, loading };
}

export default function DashboardPage() {
  return <SessionGate><DashboardOrPlatform /></SessionGate>;
}

/** The Super Admin works across organizations and has no tenant dashboard: send them to the
 *  platform view instead. */
function DashboardOrPlatform() {
  const { me } = useSession();
  const router = useRouter();
  const platform = me.role === "super_admin";
  useEffect(() => { if (platform) router.replace("/organizations"); }, [platform, router]);
  return platform ? <Loading label="Opening organizations" /> : <DashboardBody />;
}

function DashboardBody() {
  const { me, can } = useSession();
  const { data: dash } = useSWR<Dashboard>(can("dashboard:read") ? "/dashboard" : null, fetcher);
  const { tasks, loading } = useWaitingOnYou(me, can);
  const firstName = me.full_name.split(" ")[0];

  return (
    <>
      <PageHeader
        eyebrow={me.organization?.name}
        title={`Good to see you, ${firstName}`}
        meta={tasks.length > 0
          ? <span><span className="figures text-ink">{tasks.length}</span> item{tasks.length === 1 ? "" : "s"} waiting on you</span>
          : !loading && <span>Nothing is waiting on you right now.</span>}
        actions={can("pr:create") && <ButtonLink href="/purchase-requests/new" variant="primary">New purchase request</ButtonLink>}
      />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <Sheet title="Waiting on you" flush>
          {loading ? <Loading /> : tasks.length === 0 ? (
            <Empty title="You're all caught up">New requests and orders that need you will appear here.</Empty>
          ) : (
            <ul>
              {tasks.map((t) => (
                <li key={t.key} className="border-b border-rule-soft last:border-0">
                  <Link href={t.href} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-4 px-5 py-3 hover:bg-paper sm:grid-cols-[auto_1fr_auto]">
                    <span className="figures hidden w-27 text-[12.5px] text-graphite sm:block">{t.ref}</span>
                    <span className="min-w-0">
                      <span className="figures block text-[12px] text-graphite sm:hidden">{t.ref}</span>
                      <span className="block truncate text-[14px] font-medium text-ink">{t.title}</span>
                      <span className="text-[12.5px] text-graphite">
                        {t.note}{t.priority && <> · <PriorityLabel priority={t.priority} /></>}
                      </span>
                    </span>
                    <Stamp status={t.status} />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Sheet>

        {dash && <StatusBreakdown dash={dash} />}
      </div>

      {dash && (
        <>
          <Figures dash={dash} />
          <AIFigures dash={dash} />
          <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
            <SpendChart months={dash.monthly_spend} />
            <Sheet title="Top suppliers by spend" flush>
              {dash.top_suppliers.length === 0 ? <Empty title="No spend recorded yet" /> : (
                <ol>
                  {dash.top_suppliers.map((s, i) => (
                    <li key={s.id} className="flex items-baseline justify-between gap-3 border-b border-rule-soft px-5 py-2.5 last:border-0">
                      <Link href={`/suppliers/${s.id}`} className="min-w-0 truncate text-[13.5px] hover:text-ballpoint">
                        <span className="figures mr-2 text-faint">{i + 1}</span>{s.name}
                      </Link>
                      <span className="figures text-[13px]">{money(s.spend)}</span>
                    </li>
                  ))}
                </ol>
              )}
            </Sheet>
          </div>
        </>
      )}
    </>
  );
}

/** Key figures as one ruled strip, the way a ledger summary line reads. */
function Figures({ dash }: { dash: Dashboard }) {
  const items: { label: string; value: string; note?: string }[] = [
    { label: "Purchase requests", value: String(dash.total_purchase_requests) },
    { label: "Active suppliers", value: String(dash.active_suppliers) },
    { label: "Pending approvals", value: String(dash.pending_approvals),
      note: `${dash.pending_request_approvals} requests · ${dash.pending_po_approvals} orders` },
    { label: "Approved purchase orders", value: String(dash.approved_purchase_orders) },
    { label: "Procurement spend", value: money(dash.total_procurement_spend) },
    { label: "Estimated savings", value: money(dash.estimated_savings), note: "vs. average competing quote" },
  ];
  return (
    <section aria-label="Key figures" className="mt-6 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-rule bg-rule-soft sm:grid-cols-3 xl:grid-cols-6">
      {items.map((it) => (
        <div key={it.label} className="bg-sheet px-5 py-4">
          <div className="text-[11.5px] uppercase tracking-wider text-graphite">{it.label}</div>
          <div className="figures mt-1 text-[19px] font-medium text-ink">{it.value}</div>
          {it.note && <div className="mt-0.5 text-[11.5px] text-faint">{it.note}</div>}
        </div>
      ))}
    </section>
  );
}

/** AI activity for the organization, all time. Details live on the AI usage page. */
function AIFigures({ dash }: { dash: Dashboard }) {
  const items = [
    { label: "AI requests", value: count(dash.ai_requests), note: `${dash.ai_failed_requests} failed` },
    { label: "Tokens used", value: count(dash.ai_total_tokens) },
    { label: "Estimated AI cost", value: usd(dash.ai_estimated_cost_usd), note: "at list price" },
    { label: "Average AI processing time", value: duration(dash.ai_avg_latency_ms) },
  ];
  return (
    <section aria-label="AI figures" className="mt-3 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-rule bg-rule-soft xl:grid-cols-4">
      {items.map((it) => (
        <div key={it.label} className="flex items-baseline justify-between gap-3 bg-sheet px-5 py-3">
          <div className="text-[11.5px] uppercase tracking-wider text-graphite">{it.label}</div>
          <div className="text-right">
            <div className="figures text-[15px] text-ink">{it.value}</div>
            {it.note && <div className="text-[11px] text-faint">{it.note}</div>}
          </div>
        </div>
      ))}
    </section>
  );
}

const STATUS_ORDER = ["draft", "submitted", "under_review", "approved", "ordered", "rejected", "cancelled"] as const;
const STATUS_FILL: Record<string, string> = {
  draft: "bg-rule", submitted: "bg-stamp-amber/50", under_review: "bg-stamp-amber",
  approved: "bg-stamp-green", ordered: "bg-ballpoint", rejected: "bg-stamp-red", cancelled: "bg-faint/50",
};

function StatusBreakdown({ dash }: { dash: Dashboard }) {
  const total = dash.total_purchase_requests || 1;
  return (
    <Sheet title="Requests by status">
      <div className="flex h-2.5 overflow-hidden rounded-full bg-rule-soft" aria-hidden>
        {STATUS_ORDER.map((s) => {
          const n = dash.requests_by_status[s] ?? 0;
          return n ? <div key={s} className={STATUS_FILL[s]} style={{ width: `${(n / total) * 100}%` }} /> : null;
        })}
      </div>
      <ul className="mt-4 space-y-1.5">
        {STATUS_ORDER.map((s) => (
          <li key={s} className="flex items-center justify-between text-[13px]">
            <Link href={`/purchase-requests?status=${s}`} className="flex items-center gap-2 hover:text-ballpoint">
              <span className={`h-2 w-2 rounded-full ${STATUS_FILL[s]}`} />
              {humanize(s)}
            </Link>
            <span className="figures text-graphite">{dash.requests_by_status[s] ?? 0}</span>
          </li>
        ))}
      </ul>
    </Sheet>
  );
}

/** Last six months of issued spend; months without orders show as empty, not missing. */
function SpendChart({ months }: { months: Dashboard["monthly_spend"] }) {
  const byMonth = new Map(months.map((m) => [m.month.slice(0, 7), Number(m.total)]));
  const now = new Date();
  const series = Array.from({ length: 6 }, (_, i) => {
    const d = new Date(now.getFullYear(), now.getMonth() - 5 + i, 1);
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    return { key, label: d.toLocaleDateString("en-IN", { month: "short" }), value: byMonth.get(key) ?? 0 };
  });
  const max = Math.max(...series.map((s) => s.value), 1);
  return (
    <Sheet title="Spend by month" aside={`Issued purchase orders · to ${date(new Date().toISOString())}`}>
      <div className="flex h-48 items-end gap-3 border-b border-rule pt-4" role="img"
        aria-label={series.map((s) => `${s.label}: ${moneyShort(s.value)}`).join(", ")}>
        {series.map((s) => (
          <div key={s.key} className="flex h-full flex-1 flex-col justify-end">
            <div className="figures mb-1 text-center text-[11px] text-graphite">{s.value ? moneyShort(s.value) : ""}</div>
            <div className={`rounded-t-sm ${s.value ? "bg-ballpoint" : "bg-rule-soft"}`}
              style={{ height: s.value ? `${Math.max((s.value / max) * 85, 3)}%` : "2px" }} />
          </div>
        ))}
      </div>
      <div className="mt-2 flex gap-3">
        {series.map((s) => <div key={s.key} className="flex-1 text-center text-[11.5px] text-graphite">{s.label}</div>)}
      </div>
    </Sheet>
  );
}
