"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { SessionGate } from "@/components/session";
import { Stamp } from "@/components/stamp";
import { Button, ErrorNote, PageHeader, Sheet, Textarea } from "@/components/ui";
import { api, fetcher } from "@/lib/api";
import { dateTime, duration, money } from "@/lib/format";
import type {
  AssistantConversation, AssistantConversationDetail, AssistantMessage, AssistantTool, AssistantToolCall,
} from "@/lib/types";

const EXAMPLES = [
  "Tell me about Bharat Toolcraft Supplies",
  "What is the maximum advance payment we can make?",
  "Compare the quotations on PR-2026-0008",
  "Prepare a draft PO for PR-2026-0008",
];

export default function AssistantPage() {
  return <SessionGate><Assistant /></SessionGate>;
}

function Assistant() {
  const { data: tools } = useSWR<AssistantTool[]>("/assistant/tools", fetcher);
  const { data: conversations, mutate: refreshList } = useSWR<AssistantConversation[]>("/assistant/conversations", fetcher);
  const [selected, setSelected] = useState<string | null>(null);
  const { data: conv, mutate: setConv } = useSWR<AssistantConversationDetail>(
    selected ? `/assistant/conversations/${selected}` : null, fetcher);
  const [text, setText] = useState("");
  const [sending, setSending] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [conv?.messages.length, sending]);

  async function send(message: string) {
    const m = message.trim();
    if (!m || sending) return;
    setSending(m);
    setError(null);
    setText("");
    try {
      const next = await api<AssistantConversationDetail>(
        selected ? `/assistant/conversations/${selected}/messages` : "/assistant/conversations",
        { method: "POST", json: { message: m } });
      await setConv(next, { revalidate: false });
      setSelected(next.id);
      refreshList();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The assistant could not reply.");
      setText(m);
    } finally {
      setSending(null);
    }
  }

  const messages = selected ? conv?.messages ?? [] : [];

  return (
    <>
      <PageHeader eyebrow="AI" title="Assistant"
        meta="Ask about suppliers, policies and quotations. It can draft a purchase order, but nothing is created until you confirm." />

      <div className="grid gap-6 xl:grid-cols-[220px_minmax(0,1fr)_260px]">
        <nav aria-label="Conversations" className="space-y-1 xl:sticky xl:top-6 xl:self-start">
          <button onClick={() => { setSelected(null); setError(null); }}
            className={`w-full rounded-md border px-3 py-2 text-left text-[13px] ${selected === null ? "border-ink bg-sheet font-medium" : "border-rule hover:border-graphite"}`}>
            + New conversation
          </button>
          {conversations?.map((c) => (
            <button key={c.id} onClick={() => { setSelected(c.id); setError(null); }}
              className={`block w-full truncate rounded-md px-3 py-2 text-left text-[13px] ${selected === c.id ? "bg-sheet font-medium text-ink shadow-[inset_2px_0_0_var(--color-ballpoint)]" : "text-graphite hover:text-ink"}`}>
              {c.title}
              <span className="block text-[11px] text-faint">{dateTime(c.updated_at)}</span>
            </button>
          ))}
        </nav>

        <div className="min-w-0">
          <Sheet>
            <div className="min-h-[320px] space-y-6">
              {messages.length === 0 && !sending && (
                <div className="py-6">
                  <p className="text-[14px] text-graphite">Try one of these, or ask in your own words:</p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {EXAMPLES.map((ex) => (
                      <button key={ex} onClick={() => send(ex)}
                        className="rounded-full border border-rule px-3 py-1 text-[12.5px] text-graphite hover:border-graphite hover:text-ink">
                        {ex}
                      </button>
                    ))}
                  </div>
                </div>
              )}
              {messages.map((m) => <Message key={m.id} m={m} onChanged={() => setConv()} />)}
              {sending && (
                <>
                  <UserBubble text={sending} />
                  <p className="animate-pulse text-[13px] text-graphite">Working: choosing tools and checking your data…</p>
                </>
              )}
              <div ref={end} />
            </div>

            <form onSubmit={(e) => { e.preventDefault(); send(text); }} className="mt-5 border-t border-rule-soft pt-4">
              {error && <div className="mb-3"><ErrorNote>{error}</ErrorNote></div>}
              <Textarea rows={2} value={text} maxLength={2000} aria-label="Message the assistant"
                placeholder="e.g. Which quotation on PR-2026-0008 meets our payment policy?"
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(text); } }} />
              <div className="mt-2 flex items-center justify-between gap-3">
                <span className="text-[11.5px] text-faint">Enter to send · Shift+Enter for a new line</span>
                <Button type="submit" variant="primary" disabled={!!sending || !text.trim()}>
                  {sending ? "Working…" : "Send"}
                </Button>
              </div>
            </form>
          </Sheet>
        </div>

        <aside className="space-y-3 xl:sticky xl:top-6 xl:self-start">
          <div className="text-[11.5px] uppercase tracking-wider text-graphite">What it can do for you</div>
          <ul className="space-y-3">
            {tools?.map((t) => (
              <li key={t.name} className="text-[12.5px]">
                <div className="font-medium text-ink">{t.label}</div>
                <p className="text-graphite">{t.description}</p>
                {t.changes_data && <p className="mt-0.5 text-stamp-amber">Asks for your confirmation first.</p>}
              </li>
            ))}
          </ul>
          <p className="border-t border-rule-soft pt-3 text-[12px] text-faint">
            Tools follow your role&apos;s permissions. Every tool call is recorded.
          </p>
        </aside>
      </div>
    </>
  );
}

function UserBubble({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[80%] whitespace-pre-line rounded-lg bg-paper px-4 py-2.5 text-[14px] text-ink">{text}</p>
    </div>
  );
}

function Message({ m, onChanged }: { m: AssistantMessage; onChanged: () => void }) {
  if (m.role === "user") return <UserBubble text={m.content} />;
  return (
    <div className="space-y-3">
      {m.tool_calls.map((c) => <ToolSlip key={c.id} call={c} onChanged={onChanged} />)}
      <div>
        <p className={`whitespace-pre-line text-[14.5px] leading-relaxed ${m.status === "error" ? "text-stamp-red" : "text-ink"}`}>{m.content}</p>
        {m.warnings.map((w) => <p key={w} className="mt-1.5 text-[12.5px] text-stamp-amber">{w}</p>)}
        <p className="mt-1 text-[11px] text-faint">
          {[m.model, m.latency_ms != null ? duration(m.latency_ms) : null].filter(Boolean).join(" · ")}
        </p>
      </div>
    </div>
  );
}

const TOOL_LABELS: Record<string, string> = {
  get_supplier_info: "Supplier information",
  search_policies: "Policy search",
  compare_quotations: "Compare quotations",
  prepare_draft_po: "Draft purchase order",
};

function ToolSlip({ call, onChanged }: { call: AssistantToolCall; onChanged: () => void }) {
  const [open, setOpen] = useState(call.tool === "prepare_draft_po" || call.tool === "compare_quotations");
  const draft = call.tool === "prepare_draft_po" && ["pending_confirmation", "executed", "cancelled", "expired"].includes(call.status);
  if (draft) return <DraftOrder call={call} onChanged={onChanged} />;
  const hasDetail = call.status === "succeeded" && Object.keys(call.result).length > 0;
  return (
    <div className="rounded-md border border-rule-soft bg-paper/60 px-4 py-3 text-[13px]">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[11.5px] text-graphite">{TOOL_LABELS[call.tool] ?? call.tool}</span>
        <Stamp status={call.status} />
        <span className="figures ml-auto text-[11px] text-faint">{duration(call.latency_ms)}</span>
      </div>
      <p className="mt-1.5 text-graphite">{call.summary}</p>
      {hasDetail && (
        <>
          <button onClick={() => setOpen((v) => !v)} className="mt-1.5 text-[12px] text-ballpoint hover:underline">
            {open ? "Hide details" : "Show details"}
          </button>
          {open && <div className="mt-3">{renderResult(call)}</div>}
        </>
      )}
    </div>
  );
}

// --- per-tool result views ------------------------------------------------------------------

type Supplier = {
  name: string; status: string; rating: string; on_time_delivery_percent: string; payment_terms: string | null;
  completed_orders: number; orders_issued: number; order_value: string; email: string | null;
  products: { name: string; unit: string; unit_price: string; lead_time_days: number | null; in_stock: boolean }[];
  supplier_id: string; matches?: string[];
};
type PolicySections = { sections: { source_id: string; document_id: string; document_title: string; section: string | null; excerpt: string }[] };
type Comparison = {
  purchase_request: { id: string; number: string; currency: string; budget: string };
  lowest_total: string; average_total: string; note: string;
  quotations: { rank: number; supplier: string; reference: string | null; total: string; delivery_days: number | null;
    payment_terms: string | null; weighted_score: string; eligible: boolean; disqualifications: string[];
    policy_failures: string[]; policy_warnings: string[] }[];
};

function renderResult(call: AssistantToolCall) {
  if (call.tool === "get_supplier_info") {
    const s = call.result as unknown as Supplier;
    if (s.matches) return <p className="text-graphite">Matches: {s.matches.join(", ")}</p>;
    return (
      <div className="space-y-3">
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 sm:grid-cols-4">
          <Fact label="Rating" value={`${s.rating} / 5`} />
          <Fact label="On time" value={`${s.on_time_delivery_percent}%`} />
          <Fact label="Payment terms" value={s.payment_terms ?? "—"} />
          <Fact label="Orders issued" value={`${s.orders_issued} · ${money(s.order_value)}`} />
        </dl>
        {s.products.length > 0 && (
          <table className="w-full text-[12.5px]">
            <tbody>
              {s.products.map((p) => (
                <tr key={p.name} className="border-t border-rule-soft">
                  <td className="py-1 pr-2">{p.name}</td>
                  <td className="figures py-1 text-right">{money(p.unit_price)} / {p.unit}</td>
                  <td className="py-1 pl-3 text-right text-graphite">{p.lead_time_days != null ? `${p.lead_time_days} days` : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <Link href={`/suppliers/${s.supplier_id}`} className="text-[12px] text-ballpoint hover:underline">Open supplier</Link>
      </div>
    );
  }
  if (call.tool === "search_policies") {
    const r = call.result as unknown as PolicySections;
    return (
      <ul className="space-y-2.5">
        {r.sections.map((x) => (
          <li key={x.source_id}>
            <a href={`/api/backend/documents/${x.document_id}/file`} className="font-medium hover:text-ballpoint">{x.document_title}</a>
            {x.section && <span className="text-graphite"> › {x.section}</span>}
            <p className="mt-0.5 line-clamp-3 whitespace-pre-line text-[12.5px] text-graphite">{x.excerpt}</p>
          </li>
        ))}
      </ul>
    );
  }
  if (call.tool === "compare_quotations") {
    const r = call.result as unknown as Comparison;
    const cur = r.purchase_request.currency;
    return (
      <div className="space-y-2">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[520px] text-[12.5px]">
            <thead>
              <tr className="text-left text-[11px] uppercase tracking-wider text-graphite">
                <th className="py-1 pr-2 font-medium">#</th><th className="py-1 pr-2 font-medium">Supplier</th>
                <th className="py-1 pr-2 text-right font-medium">Total</th><th className="py-1 pr-2 text-right font-medium">Score</th>
                <th className="py-1 font-medium">Policy</th>
              </tr>
            </thead>
            <tbody>
              {r.quotations.map((q) => (
                <tr key={q.rank} className="border-t border-rule-soft align-top">
                  <td className="figures py-1.5 pr-2 text-faint">{q.rank}</td>
                  <td className="py-1.5 pr-2">{q.supplier}<span className="block text-[11px] text-faint">{q.reference ?? ""}{q.delivery_days != null ? ` · ${q.delivery_days} days` : ""}</span></td>
                  <td className="figures py-1.5 pr-2 text-right">{money(q.total, cur)}</td>
                  <td className="figures py-1.5 pr-2 text-right">{q.weighted_score}</td>
                  <td className="py-1.5">
                    {q.policy_failures.length || q.disqualifications.length
                      ? [...q.disqualifications, ...q.policy_failures].map((f) => <span key={f} className="block text-stamp-red">{f}</span>)
                      : <span className="text-stamp-green">Passes</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-[11.5px] text-faint">{r.note}</p>
        <Link href={`/purchase-requests/${r.purchase_request.id}`} className="text-[12px] text-ballpoint hover:underline">Open {r.purchase_request.number}</Link>
      </div>
    );
  }
  return null;
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-[11px] uppercase tracking-wider text-faint">{label}</dt>
      <dd className="figures">{value}</dd>
    </div>
  );
}

// --- the draft purchase order: the human confirmation step ----------------------------------

type Draft = {
  purchase_request: { id: string; number: string; title: string };
  supplier: string; quotation_reference: string | null; currency: string;
  items: { product_name: string; quantity: string; unit: string; unit_price: string; line_total: string }[];
  subtotal: string; tax_total: string; shipping_cost: string; total: string; budget: string;
  delivery_days: number | null; payment_terms: string | null; warranty: string | null; notes: string | null;
  policy_warnings: string[]; purchase_order_number?: string;
};

function DraftOrder({ call, onChanged }: { call: AssistantToolCall; onChanged: () => void }) {
  const d = call.result as unknown as Draft;
  const [busy, setBusy] = useState<"confirm" | "cancel" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const pending = call.status === "pending_confirmation";

  async function decide(action: "confirm" | "cancel") {
    setBusy(action);
    setError(null);
    try {
      await api(`/assistant/tool-calls/${call.id}/${action}`, { method: "POST" });
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't work.");
    } finally {
      setBusy(null);
      onChanged();
    }
  }

  return (
    <div className={`rounded-md border-2 ${pending ? "border-dashed border-stamp-amber/60" : "border-rule"} bg-sheet p-4 text-[13px]`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="font-mono text-[11.5px] text-graphite">Draft purchase order · prepared by the assistant</div>
          <div className="mt-0.5 font-display text-[17px] font-semibold text-ink">{d.supplier}</div>
          <div className="text-graphite">
            For <Link href={`/purchase-requests/${d.purchase_request.id}`} className="hover:text-ballpoint">{d.purchase_request.number}</Link> · {d.purchase_request.title}
            {d.quotation_reference && <> · quotation {d.quotation_reference}</>}
          </div>
        </div>
        <Stamp status={call.status} large animate={!pending} />
      </div>

      <table className="mt-3 w-full text-[12.5px]">
        <tbody>
          {d.items.map((i, n) => (
            <tr key={n} className="border-t border-rule-soft">
              <td className="py-1 pr-2">{i.product_name}</td>
              <td className="figures py-1 pr-2 text-right text-graphite">{i.quantity} {i.unit} × {money(i.unit_price, d.currency)}</td>
              <td className="figures py-1 text-right">{money(i.line_total, d.currency)}</td>
            </tr>
          ))}
          <tr className="border-t border-rule-soft text-graphite"><td colSpan={2} className="py-1 text-right">Tax</td><td className="figures py-1 text-right">{money(d.tax_total, d.currency)}</td></tr>
          {d.shipping_cost !== "0.00" && <tr className="text-graphite"><td colSpan={2} className="py-1 text-right">Shipping</td><td className="figures py-1 text-right">{money(d.shipping_cost, d.currency)}</td></tr>}
          <tr className="border-t border-ink"><td colSpan={2} className="py-1.5 text-right font-medium">Total</td><td className="figures py-1.5 text-right font-semibold">{money(d.total, d.currency)}</td></tr>
        </tbody>
      </table>
      <p className="mt-2 text-[12px] text-graphite">
        {[d.delivery_days != null && `Delivery in ${d.delivery_days} days`, d.payment_terms, d.warranty && `Warranty ${d.warranty}`, `Budget ${money(d.budget, d.currency)}`].filter(Boolean).join(" · ")}
      </p>
      {d.policy_warnings.map((w) => <p key={w} className="mt-1 text-[12.5px] text-stamp-amber">{w}</p>)}
      {error && <div className="mt-3"><ErrorNote>{error}</ErrorNote></div>}

      {pending && (
        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-rule-soft pt-3">
          <Button variant="primary" onClick={() => decide("confirm")} disabled={!!busy}>
            {busy === "confirm" ? "Creating…" : "Confirm and create purchase order"}
          </Button>
          <Button variant="ghost" onClick={() => decide("cancel")} disabled={!!busy}>{busy === "cancel" ? "Cancelling…" : "Cancel"}</Button>
          <span className="text-[11.5px] text-faint">It will go to an approver before it is issued. Expires {dateTime(call.expires_at)}.</span>
        </div>
      )}
      {call.status === "executed" && call.created_entity_id && (
        <p className="mt-3 text-[13px]">
          Created <Link href={`/purchase-orders/${call.created_entity_id}`} className="font-medium text-ballpoint hover:underline">{d.purchase_order_number}</Link>, awaiting approval.
        </p>
      )}
    </div>
  );
}
