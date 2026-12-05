"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import useSWR from "swr";
import { SessionGate, useSession } from "@/components/session";
import { PriorityLabel, Stamp } from "@/components/stamp";
import {
  ButtonLink, Empty, ErrorNote, Input, Loading, PageHeader, Pager, Select, Sheet, Table, Td, Th,
} from "@/components/ui";
import { fetcher, qs } from "@/lib/api";
import { date, humanize, money } from "@/lib/format";
import type { Page, PurchaseRequest } from "@/lib/types";

const STATUSES = ["draft", "submitted", "under_review", "approved", "ordered", "rejected", "cancelled"];
const LIMIT = 20;

export default function PurchaseRequestsPage() {
  return (
    <SessionGate>
      <Suspense fallback={<Loading />}>
        <RequestList />
      </Suspense>
    </SessionGate>
  );
}

function RequestList() {
  const { can } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const status = params.get("status") ?? "";
  const mine = params.get("mine") === "1";
  const [search, setSearch] = useState(params.get("q") ?? "");
  const [offset, setOffset] = useState(0);

  // Filters live in the URL so a filtered list can be bookmarked or shared.
  function setParam(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setOffset(0);
    router.replace(`${pathname}?${next}`);
  }

  const { data, error, isLoading } = useSWR<Page<PurchaseRequest>>(
    `/purchase-requests${qs({ status, mine: mine || undefined, q: params.get("q"), limit: LIMIT, offset })}`,
    fetcher,
  );
  const seesAll = can("pr:read_all");

  return (
    <>
      <PageHeader
        title="Purchase requests"
        meta={seesAll ? "All requests in your organization." : "Requests you have raised."}
        actions={can("pr:create") && <ButtonLink href="/purchase-requests/new" variant="primary">New purchase request</ButtonLink>}
      />

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <form onSubmit={(e) => { e.preventDefault(); setParam("q", search.trim()); }} className="w-full max-w-xs">
          <Input type="search" placeholder="Search title or PR number" value={search}
            onChange={(e) => setSearch(e.target.value)} aria-label="Search purchase requests" />
        </form>
        <Select value={status} onChange={(e) => setParam("status", e.target.value)} className="w-auto" aria-label="Status">
          <option value="">All statuses</option>
          {STATUSES.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
        </Select>
        {seesAll && can("pr:create") && (
          <label className="flex items-center gap-2 text-[13px] text-graphite">
            <input type="checkbox" checked={mine} onChange={(e) => setParam("mine", e.target.checked ? "1" : "")} />
            Only mine
          </label>
        )}
      </div>

      {error && <ErrorNote>{error.message}</ErrorNote>}
      <Sheet flush>
        {isLoading ? <Loading /> : !data?.items.length ? (
          <Empty title="No purchase requests match">
            {status || params.get("q") ? "Clear the filters to see everything." : can("pr:create") ? "Raise one with “New purchase request”." : null}
          </Empty>
        ) : (
          <>
            <Table>
              <thead>
                <tr>
                  <Th>Request</Th><Th>Department</Th><Th>Priority</Th>
                  {seesAll && <Th>Requested by</Th>}
                  <Th right>Budget</Th><Th>Needed by</Th><Th>Status</Th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((pr) => (
                  <tr key={pr.id} className="hover:bg-paper">
                    <Td>
                      <Link href={`/purchase-requests/${pr.id}`} className="block min-w-[220px]">
                        <span className="figures block text-[12px] text-graphite">{pr.number}</span>
                        <span className="font-medium text-ink hover:text-ballpoint">{pr.title}</span>
                      </Link>
                    </Td>
                    <Td className="text-graphite">{pr.department}</Td>
                    <Td><PriorityLabel priority={pr.priority} /></Td>
                    {seesAll && <Td className="text-graphite">{pr.requester.full_name}</Td>}
                    <Td right className="figures">{money(pr.estimated_budget, pr.currency)}</Td>
                    <Td className="figures text-[12.5px] text-graphite">{date(pr.expected_delivery_date)}</Td>
                    <Td><Stamp status={pr.status} /></Td>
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
