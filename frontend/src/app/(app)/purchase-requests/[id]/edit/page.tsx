"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { PurchaseRequestForm } from "@/components/pr-form";
import { SessionGate, useSession } from "@/components/session";
import { ErrorNote, Loading } from "@/components/ui";
import { fetcher } from "@/lib/api";
import type { PurchaseRequestDetail } from "@/lib/types";

export default function EditPurchaseRequestPage() {
  return <SessionGate><EditRequest /></SessionGate>;
}

function EditRequest() {
  const { id } = useParams<{ id: string }>();
  const { me } = useSession();
  const { data: pr, error } = useSWR<PurchaseRequestDetail>(`/purchase-requests/${id}`, fetcher);
  if (error) return <ErrorNote>{error.message}</ErrorNote>;
  if (!pr) return <Loading />;
  if (pr.status !== "draft" || pr.requester.id !== me.id) {
    return (
      <ErrorNote>
        Only the requester can edit a request, and only while it is a draft.{" "}
        <Link href={`/purchase-requests/${pr.id}`} className="underline">Back to {pr.number}</Link>
      </ErrorNote>
    );
  }
  // key: start from the saved values each time the page opens
  return <PurchaseRequestForm key={pr.id} initial={pr}
    eyebrow={<Link href={`/purchase-requests/${pr.id}`} className="hover:text-ink">{pr.number}</Link>} />;
}
