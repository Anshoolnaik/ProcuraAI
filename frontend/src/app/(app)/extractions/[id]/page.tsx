"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";
import { DecisionDialog } from "@/components/decision-dialog";
import { SessionGate, useSession } from "@/components/session";
import { Stamp } from "@/components/stamp";
import { Button, ErrorNote, Field, Input, Loading, PageHeader, Select, Sheet, Table, Td, Th } from "@/components/ui";
import { api, fetcher, qs } from "@/lib/api";
import { dateTime, money } from "@/lib/format";
import type { DocumentDetail, ExtractedItem, ExtractedQuotation, Extraction, Page, Supplier } from "@/lib/types";

export default function ExtractionPage() {
  return <SessionGate><Review /></SessionGate>;
}

const SEVERITY_STYLE = {
  error: "border-stamp-red/40 bg-stamp-red/5 text-stamp-red",
  warning: "border-stamp-amber/40 bg-stamp-amber/5 text-stamp-amber",
  info: "border-rule bg-paper text-graphite",
};

function Review() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { can } = useSession();
  const { data: ex, error, mutate } = useSWR<Extraction>(`/extractions/${id}`, fetcher);
  const { data: doc } = useSWR<DocumentDetail>(ex ? `/documents/${ex.document_id}` : null, fetcher);
  const { data: suppliers } = useSWR<Page<Supplier>>(`/suppliers${qs({ limit: 100 })}`, fetcher);
  // Only the reviewer's unsaved edits live in state; otherwise the server's data is shown.
  const [edits, setEdits] = useState<ExtractedQuotation | null>(null);
  const [supplierChoice, setSupplierChoice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState(false);

  if (error) return <ErrorNote>{error.status === 404 ? "This extraction doesn't exist or isn't visible to you." : error.message}</ErrorNote>;
  if (!ex || !doc) return <Loading />;

  const editable = ex.status === "needs_review" && can("quotation:manage");
  const errors = ex.issues.filter((i) => i.severity === "error");
  const draft = edits ?? ex.data;
  const supplierId = supplierChoice ?? ex.supplier_id ?? "";
  const dirty = edits !== null || supplierChoice !== null;
  const set = (patch: Partial<ExtractedQuotation>) => setEdits({ ...draft!, ...patch });
  const setItem = (i: number, patch: Partial<ExtractedItem>) =>
    set({ items: draft!.items.map((it, j) => (j === i ? { ...it, ...patch } : it)) });
  const toNum = (v: string) => (v.trim() === "" ? null : Number.isNaN(Number(v)) ? null : Number(v));

  async function save(): Promise<Extraction | null> {
    setBusy("save");
    setActionError(null);
    try {
      const updated = await api<Extraction>(`/extractions/${ex!.id}`, {
        method: "PATCH", json: { data: draft, supplier_id: supplierId || null },
      });
      await mutate(updated, { revalidate: false });
      setEdits(null);
      setSupplierChoice(null);
      return updated;
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Could not save corrections.");
      return null;
    } finally {
      setBusy(null);
    }
  }

  async function confirm() {
    if (dirty && !(await save())) return;
    setBusy("confirm");
    setActionError(null);
    try {
      const done = await api<Extraction>(`/extractions/${ex!.id}/confirm`, { method: "POST", json: {} });
      await mutate(done, { revalidate: false });
      if (doc?.purchase_request_id) router.push(`/purchase-requests/${doc.purchase_request_id}`);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Could not confirm.");
    } finally {
      setBusy(null);
    }
  }

  const d = draft;
  const computed = ex.computed;
  // Prefer the model's own report (a complete quote of the attack); the pattern scanner's short
  // excerpts are the fallback when the model reported nothing.
  const reported = d?.embedded_instructions ?? [];
  const injected = reported.length ? reported : doc.injection_findings.map((f) => f.excerpt);
  const detectedBy = [reported.length && "the AI model", doc.injection_findings.length && "the pattern scanner"]
    .filter(Boolean).join(" and ");

  return (
    <>
      <PageHeader
        eyebrow={doc.purchase_request_id
          ? <Link href={`/purchase-requests/${doc.purchase_request_id}`} className="hover:text-ink">Back to purchase request</Link>
          : "Document extraction"}
        title={<span className="flex flex-wrap items-center gap-x-4 gap-y-2">Review: {doc.title} <Stamp status={ex.status} large /></span>}
        meta={<>
          <span>Read by {ex.model ?? "AI"} · {dateTime(ex.created_at)}</span>
          <span>Nothing is added to your records until you confirm.</span>
        </>}
        actions={editable && <>
          <Button variant="danger" onClick={() => setRejecting(true)} disabled={busy !== null}>Reject</Button>
          {dirty && <Button onClick={save} disabled={busy !== null}>{busy === "save" ? "Saving…" : "Save corrections"}</Button>}
          <Button variant="primary" onClick={confirm} disabled={busy !== null || (!dirty && errors.length > 0)}
            title={errors.length && !dirty ? "Resolve the errors listed under Checks first" : undefined}>
            {busy === "confirm" ? "Confirming…" : "Confirm quotation"}
          </Button>
        </>}
      />

      {actionError && <div className="mb-4"><ErrorNote>{actionError}</ErrorNote></div>}
      {ex.status === "confirmed" && ex.quotation_id && (
        <div className="mb-4 rounded-md border border-stamp-green/30 bg-stamp-green/5 px-4 py-3 text-[13.5px] text-stamp-green">
          Confirmed. The quotation was added to the purchase request{ex.review_comment ? `: “${ex.review_comment}”` : "."}
        </div>
      )}
      {ex.status === "rejected" && (
        <div className="mb-4"><ErrorNote>Rejected: {ex.review_comment}</ErrorNote></div>
      )}

      {ex.status === "failed" ? <ErrorNote>{ex.error}</ErrorNote> : d && (
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
          <div className="space-y-6">
            <Sheet title="Checks" aside={dirty ? "Save to re-run checks" : `${ex.issues.length} found`}>
              {ex.issues.length === 0 ? (
                <p className="text-[13.5px] text-stamp-green">All checks passed: known supplier, complete terms, and totals that match the line items.</p>
              ) : (
                <ul className="space-y-2">
                  {[...ex.issues].sort((a, b) => (a.severity === "error" ? -1 : b.severity === "error" ? 1 : 0)).map((i, n) => (
                    <li key={n} className={`rounded-md border px-3 py-2 text-[13px] ${SEVERITY_STYLE[i.severity]}`}>
                      <span className="mr-2 font-semibold uppercase tracking-wider text-[11px]">{i.severity === "error" ? "Must fix" : i.severity === "warning" ? "Check" : "Note"}</span>
                      <span className="text-ink">{i.message}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Sheet>

            {injected.length > 0 && (
              <Sheet title="Instructions found in this document">
                <p className="mb-3 text-[13px] text-graphite">
                  This text tries to direct AI or evaluators. It was treated as data and <strong className="text-ink">not followed</strong>. Prices and terms come only from the document&apos;s commercial content, and totals are recalculated. Detected by {detectedBy}.
                </p>
                <ul className="space-y-2">
                  {injected.map((t, n) => (
                    <li key={n} className="border-l-2 border-stamp-red/60 pl-3 font-mono text-[12px] text-stamp-red">{t}</li>
                  ))}
                </ul>
              </Sheet>
            )}

            <Sheet title="Supplier">
              <div className="grid gap-4 md:grid-cols-2">
                <div className="text-[13.5px]">
                  <div className="text-[11.5px] uppercase tracking-wider text-graphite">As written in the document</div>
                  <div className="mt-0.5 font-medium">{d.supplier_name}</div>
                  <div className="text-graphite">{d.supplier_email ?? "No email"}{d.supplier_tax_id ? ` · ${d.supplier_tax_id}` : ""}</div>
                </div>
                <Field label="Matched supplier on record" hint="Documents can't add new suppliers; pick an existing one.">
                  <Select value={supplierId} disabled={!editable}
                    onChange={(e) => setSupplierChoice(e.target.value)}>
                    <option value="">No match: choose a supplier</option>
                    {suppliers?.items.map((s) => <option key={s.id} value={s.id}>{s.name}{s.status !== "active" ? ` (${s.status})` : ""}</option>)}
                  </Select>
                </Field>
              </div>
            </Sheet>

            <Sheet title="Line items" flush>
              <Table>
                <thead><tr><Th>Item</Th><Th right>Qty</Th><Th>Unit</Th><Th right>Unit price</Th><Th right>Tax %</Th><Th right>Stated amount</Th><Th right>Computed</Th></tr></thead>
                <tbody>
                  {d.items.map((it, i) => (
                    <tr key={i}>
                      <Td className="min-w-[260px]"><Input value={it.product_name} disabled={!editable} onChange={(e) => setItem(i, { product_name: e.target.value })} /></Td>
                      <Td right><Input className="figures w-24 text-right" value={it.quantity ?? ""} disabled={!editable} onChange={(e) => setItem(i, { quantity: e.target.value || null })} /></Td>
                      <Td><Input className="w-20" value={it.unit ?? ""} disabled={!editable} onChange={(e) => setItem(i, { unit: e.target.value || null })} /></Td>
                      <Td right><Input className={`figures w-28 text-right ${it.unit_price === null ? "border-stamp-red" : ""}`} value={it.unit_price ?? ""} disabled={!editable} onChange={(e) => setItem(i, { unit_price: e.target.value || null })} /></Td>
                      <Td right><Input className="figures w-16 text-right" value={it.tax_rate_percent ?? ""} disabled={!editable} onChange={(e) => setItem(i, { tax_rate_percent: e.target.value || null })} /></Td>
                      <Td right className="figures text-graphite">{it.amount_stated ? money(it.amount_stated) : "—"}</Td>
                      <Td right className="figures">{computed?.lines[i] ? money(computed.lines[i].line_total) : "—"}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
              <div className="grid gap-x-8 px-5 py-4 md:grid-cols-2">
                <dl className="space-y-1 text-[13px]">
                  <div className="mb-1 text-[11.5px] uppercase tracking-wider text-graphite">As stated in the document</div>
                  {[["Subtotal", d.subtotal_stated], ["Tax", d.tax_total_stated], ["Shipping", d.shipping_cost], ["Total", d.grand_total_stated]].map(([k, v]) => (
                    <div key={k} className="flex justify-between"><dt className="text-graphite">{k}</dt><dd className="figures">{money(v)}</dd></div>
                  ))}
                </dl>
                <dl className="space-y-1 text-[13px]">
                  <div className="mb-1 text-[11.5px] uppercase tracking-wider text-graphite">Calculated from line items (used)</div>
                  {computed ? [["Subtotal", computed.subtotal], ["Tax", computed.tax_total], ["Shipping", computed.shipping_cost], ["Total", computed.total]].map(([k, v]) => (
                    <div key={k} className={`flex justify-between ${k === "Total" ? "border-t border-rule pt-1 font-semibold" : ""}`}><dt>{k}</dt><dd className="figures">{money(v)}</dd></div>
                  )) : <p className="text-graphite">Needs a quantity and unit price on every line.</p>}
                </dl>
              </div>
            </Sheet>

            <Sheet title="Terms">
              <div className="grid gap-4 md:grid-cols-3">
                <Field label="Quotation reference"><Input value={d.quotation_reference ?? ""} disabled={!editable} onChange={(e) => set({ quotation_reference: e.target.value || null })} /></Field>
                <Field label="Quote date"><Input type="date" value={d.quote_date ?? ""} disabled={!editable} onChange={(e) => set({ quote_date: e.target.value || null })} /></Field>
                <Field label="Valid until"><Input type="date" value={d.valid_until ?? ""} disabled={!editable} onChange={(e) => set({ valid_until: e.target.value || null })} /></Field>
                <Field label="Delivery (days)"><Input className="figures" value={d.delivery_days ?? ""} disabled={!editable} onChange={(e) => set({ delivery_days: toNum(e.target.value) })} /></Field>
                <Field label="Payment terms"><Input value={d.payment_terms ?? ""} disabled={!editable} onChange={(e) => set({ payment_terms: e.target.value || null })} /></Field>
                <Field label="Credit days" hint="0 means paid in advance"><Input className="figures" value={d.payment_terms_days ?? ""} disabled={!editable} onChange={(e) => set({ payment_terms_days: toNum(e.target.value) })} /></Field>
                <Field label="Advance payment %"><Input className="figures" value={d.advance_payment_percent ?? ""} disabled={!editable} onChange={(e) => set({ advance_payment_percent: e.target.value || null })} /></Field>
                <Field label="Warranty (months)"><Input className="figures" value={d.warranty_months ?? ""} disabled={!editable} onChange={(e) => set({ warranty_months: toNum(e.target.value) })} /></Field>
                <Field label="Shipping"><Input className="figures" value={d.shipping_cost ?? ""} disabled={!editable} onChange={(e) => set({ shipping_cost: e.target.value || null })} /></Field>
              </div>
              {d.other_terms && <p className="mt-4 border-t border-rule-soft pt-3 text-[13px] text-graphite"><span className="font-medium text-ink">Other terms: </span>{d.other_terms}</p>}
              {ex.corrected_fields.length > 0 && <p className="mt-3 text-[12.5px] text-stamp-amber">Corrected by a reviewer: {ex.corrected_fields.join(", ")}. The original AI output is kept for audit.</p>}
            </Sheet>
          </div>

          <Sheet title="Original document" aside={<a className="text-ballpoint hover:underline" href={`/api/backend/documents/${doc.id}/file`}>Download</a>}>
            <pre className="max-h-[900px] overflow-auto whitespace-pre-wrap break-words font-mono text-[11.5px] leading-relaxed text-ink">{doc.text}</pre>
          </Sheet>
        </div>
      )}

      {rejecting && (
        <DecisionDialog open title="Reject this extraction" confirmLabel="Reject" variant="danger" commentRequired
          commentLabel="Reason" description="The document stays attached, but no quotation is created."
          onClose={() => setRejecting(false)}
          onConfirm={async (comment) => {
            const updated = await api<Extraction>(`/extractions/${ex.id}/reject`, { method: "POST", json: { comment } });
            await mutate(updated, { revalidate: false });
          }} />
      )}
    </>
  );
}
