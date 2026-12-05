"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";
import { DecisionDialog } from "@/components/decision-dialog";
import { SessionGate, useSession } from "@/components/session";
import { Stamp } from "@/components/stamp";
import { Timeline } from "@/components/timeline";
import { Button, ErrorNote, Field, Input, Loading, PageHeader, Sheet, Table, Td, Th } from "@/components/ui";
import { api, fetcher } from "@/lib/api";
import { date, money, qty } from "@/lib/format";
import type { PurchaseOrderDetail } from "@/lib/types";

export default function PurchaseOrderPage() {
  return <SessionGate><OrderDetail /></SessionGate>;
}

function OrderDetail() {
  const { id } = useParams<{ id: string }>();
  const { me, can } = useSession();
  const { data: po, error, mutate } = useSWR<PurchaseOrderDetail>(`/purchase-orders/${id}`, fetcher);
  const [decision, setDecision] = useState<"approve" | "reject" | null>(null);
  const [deliveredOn, setDeliveredOn] = useState(new Date().toISOString().slice(0, 10));
  const [deliverError, setDeliverError] = useState<string | null>(null);

  if (error) return <ErrorNote>{error.status === 404 ? "This purchase order doesn't exist or isn't visible to you." : error.message}</ErrorNote>;
  if (!po) return <Loading />;

  const snap = po.quotation_snapshot;
  const pending = po.status === "pending_approval";
  const preparedByMe = po.created_by_id === me.id;

  async function markDelivered() {
    setDeliverError(null);
    try {
      await mutate(await api<PurchaseOrderDetail>(`/purchase-orders/${po!.id}/deliver`, {
        method: "POST", json: { delivered_on: deliveredOn } }), { revalidate: false });
    } catch (e) {
      setDeliverError(e instanceof Error ? e.message : "Could not record the delivery.");
    }
  }

  return (
    <>
      <PageHeader
        eyebrow={<Link href="/purchase-orders" className="hover:text-ink">Purchase orders</Link>}
        title={<span className="flex flex-wrap items-center gap-x-4 gap-y-2"><span className="figures">{po.number}</span> <Stamp status={po.status} large animate /></span>}
        meta={<>
          <span>{po.supplier.name}</span>
          <Link href={`/purchase-requests/${po.purchase_request.id}`} className="hover:text-ink">
            For <span className="figures">{po.purchase_request.number}</span> · {po.purchase_request.title}
          </Link>
        </>}
        actions={pending && can("po:approve") && (
          preparedByMe ? <span className="text-[12.5px] text-graphite">You prepared this order, so another approver must decide.</span> : <>
            <Button variant="danger" onClick={() => setDecision("reject")}>Reject</Button>
            <Button variant="primary" onClick={() => setDecision("approve")}>Approve and issue</Button>
          </>
        )}
      />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="space-y-6">
          <Sheet title="Approved quotation" aside={<>Frozen when the order was prepared · <span className="figures">{snap.reference ?? "no reference"}</span></>} flush>
            <Table>
              <thead><tr><Th>Item</Th><Th right>Quantity</Th><Th right>Unit price</Th><Th right>Tax</Th><Th right>Amount</Th></tr></thead>
              <tbody>
                {snap.items.map((it, i) => (
                  <tr key={i}>
                    <Td className="font-medium">{it.product_name}</Td>
                    <Td right className="figures">{qty(it.quantity)} {it.unit}</Td>
                    <Td right className="figures">{money(it.unit_price)}</Td>
                    <Td right className="figures text-graphite">{Math.round(Number(it.tax_rate) * 100)}%</Td>
                    <Td right className="figures">{money(it.line_total)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <dl className="ml-auto max-w-xs space-y-1 px-5 py-4 text-[13.5px]">
              {[["Subtotal", snap.subtotal], ["Tax", snap.tax_total], ["Shipping", snap.shipping_cost]].map(([k, v]) => (
                <div key={k} className="flex justify-between text-graphite"><dt>{k}</dt><dd className="figures">{money(v)}</dd></div>
              ))}
              <div className="flex justify-between border-t border-rule pt-2 text-[15px] font-semibold">
                <dt>Total</dt><dd className="figures">{money(po.total, po.currency)}</dd>
              </div>
            </dl>
          </Sheet>

          <Sheet title="Terms">
            <dl className="grid gap-x-6 gap-y-3 text-[13.5px] sm:grid-cols-2">
              {[
                ["Payment", snap.payment_terms], ["Delivery", snap.delivery_days != null ? `${snap.delivery_days} days from order` : null],
                ["Warranty", snap.warranty], ["Quotation valid until", date(snap.valid_until)],
                ["Expected delivery", date(po.expected_delivery_date)], ["Delivered on", date(po.delivered_on)],
              ].map(([k, v]) => (
                <div key={k}><dt className="text-[11.5px] uppercase tracking-wider text-graphite">{k}</dt><dd className="mt-0.5">{v ?? "—"}</dd></div>
              ))}
            </dl>
            {snap.terms_conditions && <p className="mt-4 border-t border-rule-soft pt-3 text-[13px] text-graphite">{snap.terms_conditions}</p>}
            {po.notes && <p className="mt-3 text-[13px]"><span className="text-graphite">Note: </span>{po.notes}</p>}
          </Sheet>

          {po.policy_references.length > 0 && (
            <Sheet title="Policy references">
              <ul className="space-y-2 text-[13px]">
                {po.policy_references.map((r, i) => <li key={i}><span className="font-medium">{r.title}</span>{r.excerpt && <span className="block text-graphite">{r.excerpt}</span>}</li>)}
              </ul>
            </Sheet>
          )}

          {po.status === "issued" && can("po:create") && (
            <Sheet title="Record delivery">
              <div className="flex flex-wrap items-end gap-3">
                <Field label="Delivered on">
                  <Input type="date" value={deliveredOn} onChange={(e) => setDeliveredOn(e.target.value)} />
                </Field>
                <Button variant="primary" onClick={markDelivered}>Mark delivered</Button>
              </div>
              <p className="mt-2 text-[12.5px] text-graphite">Updates the supplier&apos;s on-time delivery record.</p>
              {deliverError && <div className="mt-3"><ErrorNote>{deliverError}</ErrorNote></div>}
            </Sheet>
          )}
        </div>

        <Sheet title="Approval history">
          <Timeline events={po.events} />
        </Sheet>
      </div>

      {decision && (
        <DecisionDialog
          open
          title={decision === "approve" ? "Approve and issue this order?" : "Reject this purchase order"}
          description={decision === "approve"
            ? `${money(po.total, po.currency)} to ${po.supplier.name}. The chosen quotation is accepted and the others for this request are declined.`
            : "The request stays approved, so procurement can prepare a new order."}
          confirmLabel={decision === "approve" ? "Approve and issue" : "Reject"}
          variant={decision === "approve" ? "primary" : "danger"}
          commentRequired={decision === "reject"} commentLabel={decision === "reject" ? "Reason for rejection" : "Comment"}
          onClose={() => setDecision(null)}
          onConfirm={async (comment) => {
            const updated = await api<PurchaseOrderDetail>(`/purchase-orders/${po.id}/${decision}`, {
              method: "POST", json: { comment: comment || null } });
            await mutate(updated, { revalidate: false });
          }}
        />
      )}
    </>
  );
}
