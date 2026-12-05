"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { SessionGate, useSession } from "@/components/session";
import { Stamp } from "@/components/stamp";
import { Empty, ErrorNote, Loading, PageHeader, Sheet, Table, Td, Th } from "@/components/ui";
import { fetcher } from "@/lib/api";
import { date, humanize, money, percent } from "@/lib/format";
import type { Quotation, SupplierDetail } from "@/lib/types";

export default function SupplierPage() {
  return <SessionGate><SupplierProfile /></SessionGate>;
}

function SupplierProfile() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const { data: s, error } = useSWR<SupplierDetail>(`/suppliers/${id}`, fetcher);
  const history = useSWR<Quotation[]>(can("quotation:read") ? `/suppliers/${id}/quotations` : null, fetcher);

  if (error) return <ErrorNote>{error.status === 404 ? "This supplier doesn't exist or isn't visible to you." : error.message}</ErrorNote>;
  if (!s) return <Loading />;

  return (
    <>
      <PageHeader
        eyebrow={<Link href="/suppliers" className="hover:text-ink">Suppliers</Link>}
        title={<span className="flex flex-wrap items-center gap-x-4 gap-y-2">{s.name} <Stamp status={s.status} large /></span>}
        meta={<>{s.categories.map(humanize).join(" · ")}</>}
      />
      {s.notes && <div className="mb-6"><ErrorNote>{s.notes}</ErrorNote></div>}

      <section aria-label="Performance" className="mb-6 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-rule bg-rule-soft sm:grid-cols-4">
        {[
          ["Rating", `${Number(s.rating).toFixed(2)} / 5`],
          ["On-time delivery", percent(s.on_time_delivery_rate)],
          ["Average delay", `${Number(s.avg_delivery_delay_days).toFixed(1)} days`],
          ["Completed orders", String(s.completed_orders)],
        ].map(([k, v]) => (
          <div key={k} className="bg-sheet px-5 py-4">
            <div className="text-[11.5px] uppercase tracking-wider text-graphite">{k}</div>
            <div className="figures mt-1 text-[19px]">{v}</div>
          </div>
        ))}
      </section>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="space-y-6">
          <Sheet title="Products supplied" aside={`${s.products.length} listed`} flush>
            {s.products.length === 0 ? <Empty title="No products listed" /> : (
              <Table>
                <thead><tr><Th>Product</Th><Th right>List price</Th><Th right>Lead time</Th><Th>Stock</Th></tr></thead>
                <tbody>
                  {s.products.map((p) => (
                    <tr key={p.id}>
                      <Td className="font-medium">{p.name}</Td>
                      <Td right className="figures">{money(p.unit_price)} <span className="text-graphite">/ {p.unit}</span></Td>
                      <Td right className="figures">{p.lead_time_days != null ? `${p.lead_time_days} days` : "—"}</Td>
                      <Td className={p.in_stock ? "text-stamp-green" : "text-stamp-amber"}>{p.in_stock ? "In stock" : "On order"}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </Sheet>

          {can("quotation:read") && (
            <Sheet title="Quotation history" flush>
              {!history.data ? <Loading /> : history.data.length === 0 ? <Empty title="No quotations from this supplier yet" /> : (
                <Table>
                  <thead><tr><Th>Reference</Th><Th>Date</Th><Th right>Total</Th><Th right>Delivery</Th><Th>Payment</Th><Th>Status</Th></tr></thead>
                  <tbody>
                    {history.data.map((q) => (
                      <tr key={q.id}>
                        <Td>
                          {q.purchase_request_id
                            ? <Link href={`/purchase-requests/${q.purchase_request_id}`} className="figures hover:text-ballpoint">{q.reference ?? "—"}</Link>
                            : <span className="figures">{q.reference ?? "—"}</span>}
                        </Td>
                        <Td className="figures text-[12.5px] text-graphite">{date(q.quote_date)}</Td>
                        <Td right className="figures">{money(q.total, q.currency)}</Td>
                        <Td right className="figures">{q.delivery_days != null ? `${q.delivery_days} d` : "—"}</Td>
                        <Td className="text-graphite">{q.payment_terms ?? "—"}</Td>
                        <Td><Stamp status={q.status} /></Td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              )}
            </Sheet>
          )}
        </div>

        <Sheet title="Contact">
          <dl className="space-y-3 text-[13.5px]">
            {[["Contact", s.contact_name], ["Email", s.email], ["Phone", s.phone], ["Address", s.address],
              ["Tax ID", s.tax_id], ["Payment terms", s.payment_terms]].map(([k, v]) => (
              <div key={k}>
                <dt className="text-[11.5px] uppercase tracking-wider text-graphite">{k}</dt>
                <dd className={k === "Tax ID" || k === "Phone" ? "figures" : ""}>{v ?? "—"}</dd>
              </div>
            ))}
          </dl>
        </Sheet>
      </div>
    </>
  );
}
