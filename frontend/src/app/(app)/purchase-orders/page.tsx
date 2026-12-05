"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { SessionGate } from "@/components/session";
import { Stamp } from "@/components/stamp";
import { Empty, ErrorNote, Loading, PageHeader, Pager, Select, Sheet, Table, Td, Th } from "@/components/ui";
import { fetcher, qs } from "@/lib/api";
import { date, money } from "@/lib/format";
import type { Page, PurchaseOrder } from "@/lib/types";

const LIMIT = 20;

export default function PurchaseOrdersPage() {
  return <SessionGate><OrderList /></SessionGate>;
}

function OrderList() {
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const { data, error, isLoading } = useSWR<Page<PurchaseOrder>>(
    `/purchase-orders${qs({ status, limit: LIMIT, offset })}`, fetcher);

  return (
    <>
      <PageHeader title="Purchase orders" meta="Orders prepared from approved requests and their chosen quotations." />
      <div className="mb-4">
        <Select value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }} className="w-auto" aria-label="Status">
          <option value="">All statuses</option>
          <option value="pending_approval">Awaiting approval</option>
          <option value="issued">Issued</option>
          <option value="delivered">Delivered</option>
          <option value="cancelled">Cancelled</option>
        </Select>
      </div>
      {error && <ErrorNote>{error.message}</ErrorNote>}
      <Sheet flush>
        {isLoading ? <Loading /> : !data?.items.length ? (
          <Empty title="No purchase orders yet">Orders appear here once an approved request has a chosen quotation.</Empty>
        ) : (
          <>
            <Table>
              <thead><tr><Th>Order</Th><Th>Supplier</Th><Th>For request</Th><Th right>Total</Th><Th>Expected</Th><Th>Status</Th></tr></thead>
              <tbody>
                {data.items.map((po) => (
                  <tr key={po.id} className="hover:bg-paper">
                    <Td><Link href={`/purchase-orders/${po.id}`} className="figures font-medium text-ink hover:text-ballpoint">{po.number}</Link></Td>
                    <Td>{po.supplier.name}</Td>
                    <Td>
                      <Link href={`/purchase-requests/${po.purchase_request.id}`} className="hover:text-ballpoint">
                        <span className="figures block text-[12px] text-graphite">{po.purchase_request.number}</span>
                        <span className="line-clamp-1">{po.purchase_request.title}</span>
                      </Link>
                    </Td>
                    <Td right className="figures">{money(po.total, po.currency)}</Td>
                    <Td className="figures text-[12.5px] text-graphite">{date(po.delivered_on ?? po.expected_delivery_date)}</Td>
                    <Td><Stamp status={po.status} /></Td>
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
