"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";
import { DecisionDialog } from "@/components/decision-dialog";
import { AnalysisPanel } from "@/components/analysis-panel";
import { DocumentsPanel } from "@/components/documents-panel";
import { QuotationForm } from "@/components/quotation-form";
import { SessionGate, useSession } from "@/components/session";
import { PriorityLabel, Stamp } from "@/components/stamp";
import { Timeline } from "@/components/timeline";
import { Button, ButtonLink, Empty, ErrorNote, Loading, PageHeader, Sheet, Table, Td, Th } from "@/components/ui";
import { api, fetcher, qs } from "@/lib/api";
import { date, money, qty } from "@/lib/format";
import type { Page, PurchaseOrder, PurchaseRequestDetail, Quotation } from "@/lib/types";

// Each workflow action, worded for the person clicking it. The server decides which are allowed
// (allowed_actions) and re-checks every rule when the action is posted.
const ACTIONS: Record<string, {
  label: string; title: string; description: string; variant: "primary" | "secondary" | "danger";
  commentRequired?: boolean; commentLabel?: string;
}> = {
  submit: { label: "Submit for review", title: "Submit this request?", variant: "primary",
    description: "Procurement will review it. You can't edit it after submitting unless it's sent back." },
  start_review: { label: "Start review", title: "Start reviewing this request?", variant: "primary",
    description: "Approvers will see it as ready for a decision." },
  request_changes: { label: "Send back for changes", title: "Send back to the requester", variant: "secondary",
    description: "The request returns to draft so the requester can update it.", commentRequired: true,
    commentLabel: "What needs to change" },
  approve: { label: "Approve", title: "Approve this request?", variant: "primary",
    description: "Procurement can then prepare a purchase order from a quotation." },
  reject: { label: "Reject", title: "Reject this request", variant: "danger",
    description: "The requester will see your reason.", commentRequired: true, commentLabel: "Reason for rejection" },
  cancel: { label: "Cancel request", title: "Cancel this request?", variant: "danger",
    description: "Cancelled requests can't be reopened." },
};

export default function PurchaseRequestPage() {
  return <SessionGate><RequestDetail /></SessionGate>;
}

function RequestDetail() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { can, me } = useSession();
  const { data: pr, error, mutate } = useSWR<PurchaseRequestDetail>(`/purchase-requests/${id}`, fetcher);
  const quotes = useSWR<Page<Quotation>>(
    can("quotation:read") ? `/quotations${qs({ purchase_request_id: id, limit: 50 })}` : null, fetcher);
  const orders = useSWR<Page<PurchaseOrder>>(
    can("po:read") ? `/purchase-orders${qs({ purchase_request_id: id, limit: 10 })}` : null, fetcher);
  const [action, setAction] = useState<string | null>(null);
  const [orderFrom, setOrderFrom] = useState<Quotation | null>(null);
  const [addingQuote, setAddingQuote] = useState(false);

  if (error) return <ErrorNote>{error.status === 404 ? "This purchase request doesn't exist or isn't visible to you." : error.message}</ErrorNote>;
  if (!pr) return <Loading />;

  const openOrder = orders.data?.items.find((o) => o.status !== "cancelled");
  const canOrder = pr.status === "approved" && can("po:create") && !openOrder;
  const cfg = action ? ACTIONS[action] : null;
  // Same states the API accepts quotations for (services/quotations.py QUOTABLE_PR_STATES).
  const canAddQuote = can("quotation:manage") && ["submitted", "under_review", "approved"].includes(pr.status);
  const lowest = quotes.data?.items.reduce<Quotation | null>(
    (best, q) => (!best || Number(q.total) < Number(best.total) ? q : best), null);

  return (
    <>
      <PageHeader
        eyebrow={<Link href="/purchase-requests" className="hover:text-ink">Purchase requests</Link>}
        title={<span className="flex flex-wrap items-center gap-x-4 gap-y-2">{pr.title} <Stamp status={pr.status} large animate /></span>}
        meta={<>
          <span className="figures text-ink">{pr.number}</span>
          <span>{pr.department}</span>
          <span>Raised by {pr.requester.full_name}</span>
          <PriorityLabel priority={pr.priority} />
        </>}
        actions={<>
          {pr.status === "draft" && pr.requester.id === me.id && (
            <ButtonLink href={`/purchase-requests/${pr.id}/edit`}>Edit</ButtonLink>
          )}
          {pr.allowed_actions.map((a) => (
            <Button key={a} variant={ACTIONS[a]?.variant ?? "secondary"} onClick={() => setAction(a)}>
              {ACTIONS[a]?.label ?? a}
            </Button>
          ))}
        </>}
      />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="space-y-6">
          <Sheet flush>
            <dl className="grid grid-cols-2 gap-px bg-rule-soft sm:grid-cols-4">
              {[
                ["Estimated budget", money(pr.estimated_budget, pr.currency)],
                ["Needed by", date(pr.expected_delivery_date)],
                ["Submitted", date(pr.submitted_at)],
                ["Decided", date(pr.decided_at)],
              ].map(([k, v]) => (
                <div key={k} className="bg-sheet px-5 py-3.5">
                  <dt className="text-[11.5px] uppercase tracking-wider text-graphite">{k}</dt>
                  <dd className="figures mt-0.5 text-[15px]">{v}</dd>
                </div>
              ))}
            </dl>
            {pr.description && <p className="border-t border-rule-soft px-5 py-4 text-[13.5px] text-graphite">{pr.description}</p>}
          </Sheet>

          <Sheet title="Items" flush>
            {pr.items.length === 0 ? <Empty title="No items yet">Add at least one item before submitting.</Empty> : (
              <Table>
                <thead><tr><Th>Item</Th><Th right>Quantity</Th><Th right>Est. unit price</Th></tr></thead>
                <tbody>
                  {pr.items.map((it) => (
                    <tr key={it.id}>
                      <Td><span className="font-medium">{it.name}</span>{it.description && <span className="block text-[12.5px] text-graphite">{it.description}</span>}</Td>
                      <Td right className="figures">{qty(it.quantity)} {it.unit}</Td>
                      <Td right className="figures">{money(it.estimated_unit_price)}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </Sheet>

          <DocumentsPanel purchaseRequestId={pr.id} canAddQuotes={canAddQuote} />

          {(can("workflow:run") || can("workflow:approve")) && ["submitted", "under_review", "approved"].includes(pr.status) && (
            <AnalysisPanel purchaseRequestId={pr.id} />
          )}

          {can("quotation:read") && (
            <Sheet title="Quotations" flush aside={<span className="flex items-center gap-3">
              {quotes.data && `${quotes.data.total} received`}
              {canAddQuote && !addingQuote && <Button onClick={() => setAddingQuote(true)}>Add quotation</Button>}
            </span>}>
              {!quotes.data ? <Loading /> : quotes.data.items.length === 0 ? (
                <Empty title="No quotations yet">Quotations from suppliers for this request will be compared here.</Empty>
              ) : (
                <Table>
                  <thead><tr><Th>Supplier</Th><Th right>Total</Th><Th right>Delivery</Th><Th>Payment</Th><Th>Valid until</Th><Th>Status</Th>{canOrder && <Th />}</tr></thead>
                  <tbody>
                    {quotes.data.items.map((q) => (
                      <tr key={q.id}>
                        <Td>
                          <Link href={`/suppliers/${q.supplier.id}`} className="font-medium hover:text-ballpoint">{q.supplier.name}</Link>
                          <span className="figures block text-[12px] text-graphite">{q.reference ?? "No reference"}</span>
                        </Td>
                        <Td right className="figures">
                          {money(q.total, q.currency)}
                          {q.id === lowest?.id && quotes.data!.items.length > 1 && <span className="block text-[11px] text-stamp-green">Lowest total</span>}
                        </Td>
                        <Td right className="figures">{q.delivery_days != null ? `${q.delivery_days} days` : "—"}</Td>
                        <Td className="text-graphite">{q.payment_terms ?? "—"}</Td>
                        <Td className="figures text-[12.5px] text-graphite">{date(q.valid_until)}</Td>
                        <Td><Stamp status={q.status} /></Td>
                        {canOrder && <Td right><Button onClick={() => setOrderFrom(q)}>Prepare PO</Button></Td>}
                      </tr>
                    ))}
                  </tbody>
                </Table>
              )}
            </Sheet>
          )}

          {addingQuote && (
            <QuotationForm
              purchaseRequestId={pr.id} currency={pr.currency} prItems={pr.items}
              onCancel={() => setAddingQuote(false)}
              onSaved={async () => { setAddingQuote(false); await quotes.mutate(); }}
            />
          )}

          {openOrder && (
            <Sheet title="Purchase order">
              <Link href={`/purchase-orders/${openOrder.id}`} className="flex items-center justify-between gap-3 hover:text-ballpoint">
                <span><span className="figures">{openOrder.number}</span> · {openOrder.supplier.name} · <span className="figures">{money(openOrder.total)}</span></span>
                <Stamp status={openOrder.status} />
              </Link>
            </Sheet>
          )}
        </div>

        <Sheet title="Activity">
          <Timeline events={pr.events} />
        </Sheet>
      </div>

      {cfg && action && (
        <DecisionDialog
          open title={cfg.title} description={cfg.description} confirmLabel={cfg.label}
          variant={cfg.variant === "danger" ? "danger" : "primary"}
          commentRequired={cfg.commentRequired} commentLabel={cfg.commentLabel}
          onClose={() => setAction(null)}
          onConfirm={async (comment) => {
            const updated = await api<PurchaseRequestDetail>(`/purchase-requests/${pr.id}/transitions`, {
              method: "POST", json: { action, comment: comment || null },
            });
            await mutate(updated, { revalidate: false });
          }}
        />
      )}
      {orderFrom && (
        <DecisionDialog
          open title="Prepare purchase order"
          description={`From ${orderFrom.supplier.name}'s quotation for ${money(orderFrom.total, orderFrom.currency)}. An approver must approve it before it's issued.`}
          confirmLabel="Prepare purchase order" commentLabel="Note for the approver"
          onClose={() => setOrderFrom(null)}
          onConfirm={async (comment) => {
            const po = await api<{ id: string }>("/purchase-orders", {
              method: "POST", json: { purchase_request_id: pr.id, quotation_id: orderFrom.id, notes: comment || null },
            });
            router.push(`/purchase-orders/${po.id}`);
          }}
        />
      )}
    </>
  );
}
