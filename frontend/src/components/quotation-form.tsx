"use client";

import { useState } from "react";
import useSWR from "swr";
import { Button, ErrorNote, Field, Input, Select, Sheet } from "@/components/ui";
import { api, fetcher, qs } from "@/lib/api";
import type { Page, PRItem, Quotation, Supplier } from "@/lib/types";

type Line = { product_name: string; quantity: string; unit: string; unit_price: string; tax_percent: string };

/** Convert a percentage typed by a person ("18") to the API's fraction ("0.18") without floats. */
function percentToFraction(p: string): string {
  const [whole, frac = ""] = (p.trim() || "0").split(".");
  const digits = (whole.replace(/^0+/, "") || "0").padStart(3, "0") + frac;
  const out = `${digits.slice(0, -2 - frac.length) || "0"}.${digits.slice(-2 - frac.length)}`;
  return out.replace(/^0+(?=\d)/, "");
}

// Manual entry of a supplier quotation against a purchase request. The form sends line items only:
// subtotal, tax and total are calculated by the server, never here.
export function QuotationForm({ purchaseRequestId, currency, prItems, onSaved, onCancel }: {
  purchaseRequestId: string;
  currency: string;
  prItems: PRItem[];
  onSaved: (q: Quotation) => void;
  onCancel: () => void;
}) {
  const { data: suppliers } = useSWR<Page<Supplier>>(`/suppliers${qs({ status: "active", limit: 100 })}`, fetcher);
  const [supplierId, setSupplierId] = useState("");
  const [reference, setReference] = useState("");
  const [validUntil, setValidUntil] = useState("");
  const [deliveryDays, setDeliveryDays] = useState("");
  const [paymentTerms, setPaymentTerms] = useState("Net 30");
  const [paymentDays, setPaymentDays] = useState("30");
  const [warranty, setWarranty] = useState("12 months");
  const [shipping, setShipping] = useState("0");
  const [lines, setLines] = useState<Line[]>(
    prItems.map((i) => ({ product_name: i.name, quantity: i.quantity, unit: i.unit, unit_price: "", tax_percent: "18" })),
  );
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const setLine = (i: number, patch: Partial<Line>) =>
    setLines((prev) => prev.map((l, j) => (j === i ? { ...l, ...patch } : l)));

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const q = await api<Quotation>("/quotations", {
        method: "POST",
        json: {
          supplier_id: supplierId,
          purchase_request_id: purchaseRequestId,
          currency,
          reference: reference || null,
          valid_until: validUntil || null,
          delivery_days: deliveryDays ? Number(deliveryDays) : null,
          payment_terms: paymentTerms || null,
          payment_terms_days: paymentDays ? Number(paymentDays) : null,
          warranty: warranty || null,
          shipping_cost: shipping || "0",
          items: lines.map((l) => ({
            product_name: l.product_name, quantity: l.quantity, unit: l.unit || "unit",
            unit_price: l.unit_price, tax_rate: percentToFraction(l.tax_percent),
          })),
        },
      });
      onSaved(q);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the quotation.");
      setBusy(false);
    }
  }

  return (
    <Sheet title="Add quotation" aside="Totals are calculated when you save.">
      <form onSubmit={save} className="space-y-5">
        <div className="grid gap-4 md:grid-cols-3">
          <Field label="Supplier">
            <Select required value={supplierId} onChange={(e) => setSupplierId(e.target.value)}>
              <option value="">Choose an active supplier</option>
              {suppliers?.items.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </Select>
          </Field>
          <Field label="Supplier's quote reference">
            <Input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="e.g. BTS-Q-26-1184" />
          </Field>
          <Field label="Valid until">
            <Input type="date" value={validUntil} onChange={(e) => setValidUntil(e.target.value)} />
          </Field>
          <Field label="Delivery (days from order)">
            <Input type="number" min="0" max="365" value={deliveryDays} onChange={(e) => setDeliveryDays(e.target.value)} className="figures" />
          </Field>
          <Field label="Payment terms">
            <Input value={paymentTerms} onChange={(e) => setPaymentTerms(e.target.value)} />
          </Field>
          <Field label="Credit days" hint="0 for advance payment.">
            <Input type="number" min="0" max="365" value={paymentDays} onChange={(e) => setPaymentDays(e.target.value)} className="figures" />
          </Field>
          <Field label="Warranty">
            <Input value={warranty} onChange={(e) => setWarranty(e.target.value)} />
          </Field>
          <Field label={`Shipping (${currency})`}>
            <Input type="number" min="0" step="0.01" value={shipping} onChange={(e) => setShipping(e.target.value)} className="figures" />
          </Field>
        </div>

        <div>
          <div className="mb-2 text-[12px] font-medium text-graphite">Quoted items</div>
          <div className="space-y-2">
            {lines.map((l, i) => (
              <div key={i} className="grid items-end gap-3 md:grid-cols-[1fr_110px_90px_140px_90px]">
                <Field label="Item"><Input required value={l.product_name} onChange={(e) => setLine(i, { product_name: e.target.value })} /></Field>
                <Field label="Quantity"><Input required type="number" min="0.001" step="any" value={l.quantity} className="figures" onChange={(e) => setLine(i, { quantity: e.target.value })} /></Field>
                <Field label="Unit"><Input value={l.unit} onChange={(e) => setLine(i, { unit: e.target.value })} /></Field>
                <Field label={`Unit price (${currency})`}><Input required type="number" min="0" step="0.01" value={l.unit_price} className="figures" onChange={(e) => setLine(i, { unit_price: e.target.value })} /></Field>
                <Field label="Tax %"><Input required type="number" min="0" max="100" step="0.01" value={l.tax_percent} className="figures" onChange={(e) => setLine(i, { tax_percent: e.target.value })} /></Field>
              </div>
            ))}
          </div>
        </div>

        {error && <ErrorNote>{error}</ErrorNote>}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={busy || !supplierId}>{busy ? "Saving…" : "Save quotation"}</Button>
        </div>
      </form>
    </Sheet>
  );
}

export { percentToFraction };
