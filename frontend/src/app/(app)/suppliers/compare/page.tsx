"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, type ReactNode } from "react";
import useSWR from "swr";
import { SessionGate } from "@/components/session";
import { Stamp } from "@/components/stamp";
import { ErrorNote, Loading, PageHeader, Sheet } from "@/components/ui";
import { fetcher, qs } from "@/lib/api";
import { money, percent } from "@/lib/format";
import type { SupplierComparison } from "@/lib/types";

type Row = SupplierComparison["suppliers"][number];

// Facts side by side; the best value in each row is marked. This is a factual comparison of the
// suppliers' records; the AI-weighted recommendation for a specific request comes later.
const ROWS: { label: string; best?: string; render: (r: Row) => ReactNode }[] = [
  { label: "Status", render: (r) => <Stamp status={r.supplier.status} /> },
  { label: "Rating", best: "rating", render: (r) => `${Number(r.supplier.rating).toFixed(2)} / 5` },
  { label: "On-time delivery", best: "on_time_delivery_rate", render: (r) => percent(r.supplier.on_time_delivery_rate) },
  { label: "Average delay", best: "avg_delivery_delay_days", render: (r) => `${Number(r.supplier.avg_delivery_delay_days).toFixed(1)} days` },
  { label: "Payment terms", best: "payment_terms_days", render: (r) => r.supplier.payment_terms ?? "—" },
  { label: "Avg. quoted delivery", best: "avg_quoted_delivery_days", render: (r) => r.avg_quoted_delivery_days != null ? `${r.avg_quoted_delivery_days} days` : "—" },
  { label: "Quotations received", render: (r) => r.quotation_count },
  { label: "Quotations accepted", render: (r) => r.accepted_quotation_count },
  { label: "Spend to date", render: (r) => money(r.total_spend) },
  { label: "Completed orders", render: (r) => r.supplier.completed_orders },
];

export default function ComparePage() {
  return <SessionGate><Suspense fallback={<Loading />}><Comparison /></Suspense></SessionGate>;
}

function Comparison() {
  const ids = useSearchParams().getAll("ids");
  const { data, error } = useSWR<SupplierComparison>(ids.length >= 2 ? `/suppliers/compare${qs({ ids })}` : null, fetcher);

  return (
    <>
      <PageHeader eyebrow={<Link href="/suppliers" className="hover:text-ink">Suppliers</Link>} title="Compare suppliers"
        meta="The best value in each row is marked." />
      {ids.length < 2 && <ErrorNote>Choose at least two suppliers on the Suppliers page to compare them.</ErrorNote>}
      {error && <ErrorNote>{error.message}</ErrorNote>}
      {ids.length >= 2 && !data && !error && <Loading />}
      {data && (
        <Sheet flush>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-[13.5px]">
              <thead>
                <tr>
                  <th className="w-48 border-b border-rule px-5 py-3" />
                  {data.suppliers.map((r) => (
                    <th key={r.supplier.id} className="border-b border-rule px-5 py-3 text-left align-bottom">
                      <Link href={`/suppliers/${r.supplier.id}`} className="font-display text-[16px] font-bold hover:text-ballpoint">{r.supplier.name}</Link>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {ROWS.map((row) => (
                  <tr key={row.label}>
                    <th scope="row" className="border-b border-rule-soft px-5 py-2.5 text-left text-[12px] font-medium uppercase tracking-wider text-graphite">{row.label}</th>
                    {data.suppliers.map((r) => {
                      const isBest = row.best && data.best[row.best] === r.supplier.id;
                      return (
                        <td key={r.supplier.id} className={`figures border-b border-rule-soft px-5 py-2.5 ${isBest ? "bg-stamp-green/5 font-semibold text-stamp-green" : ""}`}>
                          {row.render(r)}{isBest && <span className="ml-2 text-[11px] font-normal">best</span>}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Sheet>
      )}
    </>
  );
}
