"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";
import { SessionGate, useSession } from "@/components/session";
import { Stamp } from "@/components/stamp";
import {
  Button, Empty, ErrorNote, Input, Loading, PageHeader, Pager, Select, Sheet, Table, Td, Th,
} from "@/components/ui";
import { fetcher, qs } from "@/lib/api";
import { humanize, percent } from "@/lib/format";
import type { Page, Supplier } from "@/lib/types";

const LIMIT = 25;
const MAX_COMPARE = 5;

export default function SuppliersPage() {
  return <SessionGate><SupplierList /></SessionGate>;
}

function SupplierList() {
  const { can } = useSession();
  const router = useRouter();
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const [minRating, setMinRating] = useState("");
  const [sort, setSort] = useState("name");
  const [offset, setOffset] = useState(0);
  const [picked, setPicked] = useState<string[]>([]);

  const { data: categories } = useSWR<string[]>("/suppliers/categories", fetcher);
  const { data, error, isLoading } = useSWR<Page<Supplier>>(
    `/suppliers${qs({ q, category, status, min_rating: minRating, sort, limit: LIMIT, offset })}`, fetcher);
  const canCompare = can("quotation:read");

  const toggle = (id: string) =>
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : p.length < MAX_COMPARE ? [...p, id] : p));
  const reset = <T,>(set: (v: T) => void) => (v: T) => { set(v); setOffset(0); };

  return (
    <>
      <PageHeader
        title="Suppliers"
        meta="Search by supplier, contact or product supplied."
        actions={canCompare && (
          <Button variant="primary" disabled={picked.length < 2}
            onClick={() => router.push(`/suppliers/compare${qs({ ids: picked })}`)}>
            Compare {picked.length > 0 ? `(${picked.length})` : ""}
          </Button>
        )}
      />

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <form onSubmit={(e) => { e.preventDefault(); reset(setQ)(search.trim()); }} className="w-full max-w-xs">
          <Input type="search" placeholder="e.g. bearings, Bharat, Suresh" value={search}
            onChange={(e) => setSearch(e.target.value)} aria-label="Search suppliers" />
        </form>
        <Select value={category} onChange={(e) => reset(setCategory)(e.target.value)} className="w-auto" aria-label="Category">
          <option value="">All categories</option>
          {categories?.map((c) => <option key={c} value={c}>{humanize(c)}</option>)}
        </Select>
        <Select value={status} onChange={(e) => reset(setStatus)(e.target.value)} className="w-auto" aria-label="Status">
          <option value="">Any status</option>
          <option value="active">Active</option><option value="inactive">Inactive</option><option value="blocked">Blocked</option>
        </Select>
        <Select value={minRating} onChange={(e) => reset(setMinRating)(e.target.value)} className="w-auto" aria-label="Minimum rating">
          <option value="">Any rating</option>
          <option value="4">4.0 and up</option><option value="3.5">3.5 and up</option><option value="3">3.0 and up</option>
        </Select>
        <Select value={sort} onChange={(e) => setSort(e.target.value)} className="w-auto" aria-label="Sort by">
          <option value="name">Sort: name</option><option value="rating">Sort: rating</option>
          <option value="on_time">Sort: on-time delivery</option><option value="newest">Sort: newest</option>
        </Select>
      </div>
      {canCompare && <p className="mb-3 text-[12.5px] text-graphite">Tick 2–{MAX_COMPARE} suppliers to compare them side by side.</p>}

      {error && <ErrorNote>{error.message}</ErrorNote>}
      <Sheet flush>
        {isLoading ? <Loading /> : !data?.items.length ? (
          <Empty title="No suppliers match">Try a broader search or clear the filters.</Empty>
        ) : (
          <>
            <Table>
              <thead><tr>
                {canCompare && <Th className="w-10"><span className="sr-only">Compare</span></Th>}
                <Th>Supplier</Th><Th>Categories</Th><Th right>Rating</Th><Th right>On time</Th><Th>Payment terms</Th><Th>Status</Th>
              </tr></thead>
              <tbody>
                {data.items.map((s) => (
                  <tr key={s.id} className="hover:bg-paper">
                    {canCompare && (
                      <Td>
                        <input type="checkbox" checked={picked.includes(s.id)} onChange={() => toggle(s.id)}
                          disabled={!picked.includes(s.id) && picked.length >= MAX_COMPARE} aria-label={`Compare ${s.name}`} />
                      </Td>
                    )}
                    <Td>
                      <Link href={`/suppliers/${s.id}`} className="font-medium text-ink hover:text-ballpoint">{s.name}</Link>
                      <span className="block text-[12.5px] text-graphite">{s.contact_name ?? "No contact"}{s.email ? ` · ${s.email}` : ""}</span>
                    </Td>
                    <Td className="text-[12.5px] text-graphite">{s.categories.map(humanize).join(", ")}</Td>
                    <Td right className="figures">{Number(s.rating).toFixed(1)}</Td>
                    <Td right className="figures">{percent(s.on_time_delivery_rate)}</Td>
                    <Td className="text-graphite">{s.payment_terms ?? "—"}</Td>
                    <Td><Stamp status={s.status} /></Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pager total={data.total} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </Sheet>
    </>
  );
}
