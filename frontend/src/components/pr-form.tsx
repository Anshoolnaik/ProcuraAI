"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useSession } from "@/components/session";
import { Button, ErrorNote, Field, Input, PageHeader, Select, Sheet, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import type { PurchaseRequestDetail } from "@/lib/types";

type ItemDraft = { name: string; quantity: string; unit: string; estimated_unit_price: string; description: string };
const blankItem = (): ItemDraft => ({ name: "", quantity: "1", unit: "unit", estimated_unit_price: "", description: "" });

/** Create a purchase request, or edit a draft (`initial`). Both can save a draft or submit it. */
export function PurchaseRequestForm({ initial, eyebrow }: { initial?: PurchaseRequestDetail; eyebrow?: React.ReactNode }) {
  const { me } = useSession();
  const router = useRouter();
  const [title, setTitle] = useState(initial?.title ?? "");
  const [department, setDepartment] = useState(initial?.department ?? me.department ?? "");
  const [priority, setPriority] = useState<string>(initial?.priority ?? "medium");
  const [budget, setBudget] = useState(initial?.estimated_budget ?? "");
  const [needBy, setNeedBy] = useState(initial?.expected_delivery_date ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [items, setItems] = useState<ItemDraft[]>(
    initial?.items.length
      ? initial.items.map((i) => ({ name: i.name, quantity: i.quantity, unit: i.unit,
          estimated_unit_price: i.estimated_unit_price ?? "", description: i.description ?? "" }))
      : [blankItem()]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"draft" | "submit" | null>(null);

  const updateItem = (i: number, patch: Partial<ItemDraft>) =>
    setItems((prev) => prev.map((it, j) => (j === i ? { ...it, ...patch } : it)));

  async function save(submit: boolean) {
    setError(null);
    setBusy(submit ? "submit" : "draft");
    try {
      const json = {
        title, department, priority, description: description || null,
        estimated_budget: budget,
        expected_delivery_date: needBy || null,
        items: items.filter((i) => i.name.trim()).map((i) => ({
          name: i.name.trim(), quantity: i.quantity, unit: i.unit || "unit",
          estimated_unit_price: i.estimated_unit_price || null, description: i.description || null,
        })),
      };
      const pr = initial
        ? await api<PurchaseRequestDetail>(`/purchase-requests/${initial.id}`, { method: "PATCH", json })
        : await api<PurchaseRequestDetail>("/purchase-requests", { method: "POST", json });
      if (submit) {
        await api(`/purchase-requests/${pr.id}/transitions`, { method: "POST", json: { action: "submit" } });
      }
      router.push(`/purchase-requests/${pr.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save the request.");
      setBusy(null);
    }
  }

  return (
    <>
      <PageHeader eyebrow={eyebrow ?? "Purchase requests"}
        title={initial ? `Edit ${initial.number}` : "New purchase request"}
        meta={initial ? "Only drafts can be edited. Save your changes, or submit the request for review."
          : "Save as a draft to finish later, or submit it for review now."} />
      <form onSubmit={(e) => { e.preventDefault(); save(true); }} className="space-y-6">
        <Sheet title="What you need">
          <div className="grid gap-4 md:grid-cols-2">
            <div className="md:col-span-2">
              <Field label="Title">
                <Input required minLength={3} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g. Safety gloves for the Q1 shutdown" />
              </Field>
            </div>
            <Field label="Department">
              <Input required minLength={2} value={department} onChange={(e) => setDepartment(e.target.value)} />
            </Field>
            <Field label="Priority">
              <Select value={priority} onChange={(e) => setPriority(e.target.value)}>
                <option value="low">Low</option><option value="medium">Medium</option>
                <option value="high">High</option><option value="urgent">Urgent</option>
              </Select>
            </Field>
            <Field label="Estimated budget (₹)" hint="Including taxes and delivery.">
              <Input required type="number" min="1" step="0.01" inputMode="decimal" value={budget}
                onChange={(e) => setBudget(e.target.value)} className="figures" />
            </Field>
            <Field label="Needed by">
              <Input type="date" value={needBy} onChange={(e) => setNeedBy(e.target.value)} />
            </Field>
            <div className="md:col-span-2">
              <Field label="Why it's needed (optional)">
                <Textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
              </Field>
            </div>
          </div>
        </Sheet>

        <Sheet title="Items" aside={`${items.length} line${items.length === 1 ? "" : "s"}`}>
          <div className="space-y-3">
            {items.map((item, i) => (
              <div key={i} className="grid items-end gap-3 border-b border-rule-soft pb-3 last:border-0 md:grid-cols-[minmax(0,1fr)_100px_100px_150px_auto]">
                <Field label="Item">
                  <Input value={item.name} onChange={(e) => updateItem(i, { name: e.target.value })} placeholder="Item name or specification" />
                </Field>
                <Field label="Quantity">
                  <Input type="number" min="0.001" step="any" value={item.quantity} className="figures"
                    onChange={(e) => updateItem(i, { quantity: e.target.value })} />
                </Field>
                <Field label="Unit">
                  <Input value={item.unit} onChange={(e) => updateItem(i, { unit: e.target.value })} />
                </Field>
                <Field label="Est. unit price (₹)">
                  <Input type="number" min="0" step="0.01" value={item.estimated_unit_price} className="figures"
                    onChange={(e) => updateItem(i, { estimated_unit_price: e.target.value })} />
                </Field>
                <Button type="button" variant="ghost" disabled={items.length === 1}
                  onClick={() => setItems((prev) => prev.filter((_, j) => j !== i))} aria-label={`Remove item ${i + 1}`}>
                  Remove
                </Button>
              </div>
            ))}
          </div>
          <Button type="button" className="mt-3" onClick={() => setItems((prev) => [...prev, blankItem()])}>Add item</Button>
        </Sheet>

        {error && <ErrorNote>{error}</ErrorNote>}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={() => save(false)} disabled={busy !== null}>
            {busy === "draft" ? "Saving…" : initial ? "Save changes" : "Save draft"}
          </Button>
          <Button type="submit" variant="primary" disabled={busy !== null}>
            {busy === "submit" ? "Submitting…" : "Submit for review"}
          </Button>
        </div>
      </form>
    </>
  );
}
