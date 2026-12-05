"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";
import { useSession } from "@/components/session";
import { Stamp } from "@/components/stamp";
import { Button, ErrorNote, Field, Input, Sheet } from "@/components/ui";
import { api, fetcher, qs } from "@/lib/api";
import { dateTime } from "@/lib/format";
import type { WorkflowRun, WorkflowRunDetail } from "@/lib/types";

const CRITERIA: [string, string][] = [
  ["cost", "Total cost"], ["delivery", "Delivery time"], ["payment_terms", "Payment terms"],
  ["availability", "Availability"], ["performance", "Supplier track record"],
];

/** Start an AI analysis of the request's quotations, or jump to the latest one. */
export function AnalysisPanel({ purchaseRequestId }: { purchaseRequestId: string }) {
  const { can } = useSession();
  const router = useRouter();
  const { data: runs } = useSWR<WorkflowRun[]>(`/workflows${qs({ purchase_request_id: purchaseRequestId })}`, fetcher);
  const latest = runs?.[0];
  const [editing, setEditing] = useState(false);
  const [weights, setWeights] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const open = latest && ["queued", "running", "waiting_review", "waiting_approval"].includes(latest.status);

  async function startRun() {
    setBusy(true);
    setError(null);
    try {
      const body: Record<string, unknown> = { purchase_request_id: purchaseRequestId };
      if (editing) body.weights = Object.fromEntries(Object.entries(weights).map(([k, v]) => [k, v || "0"]));
      const run = await api<WorkflowRunDetail>("/workflows", { method: "POST", json: body });
      router.push(`/workflows/${run.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start the analysis.");
      setBusy(false);
    }
  }

  return (
    <Sheet title="AI analysis" aside={latest && <Link href={`/workflows/${latest.id}`} className="text-ballpoint hover:underline">Open latest</Link>}>
      <p className="text-[13px] text-graphite">
        Reads the quotation documents, scores each supplier on your weighted criteria, checks every quotation against your policies,
        and recommends one. Nothing is ordered until an approver decides.
      </p>
      {latest && (
        <div className="mt-3 flex flex-wrap items-center gap-3 text-[13px]">
          <Stamp status={latest.status} />
          <span className="text-graphite">Started {dateTime(latest.created_at)}</span>
          {latest.result?.outcome && <span>Outcome: {latest.result.outcome}</span>}
        </div>
      )}
      {error && <div className="mt-3"><ErrorNote>{error}</ErrorNote></div>}
      {can("workflow:run") && !open && (
        <div className="mt-4">
          {editing && (
            <div className="mb-3 grid gap-3 sm:grid-cols-5">
              {CRITERIA.map(([k, label]) => (
                <Field key={k} label={label}>
                  <Input type="number" min="0" step="0.05" className="figures" value={weights[k] ?? (latest?.weights[k] ?? "")}
                    placeholder="org default" onChange={(e) => setWeights((w) => ({ ...w, [k]: e.target.value }))} />
                </Field>
              ))}
              <p className="text-[12px] text-faint sm:col-span-5">Relative importance; values are scaled to add up to 100%. Leave blank to use 0.</p>
            </div>
          )}
          <div className="flex items-center gap-3">
            <Button variant="primary" onClick={startRun} disabled={busy}>{busy ? "Starting…" : latest ? "Run a new analysis" : "Run AI analysis"}</Button>
            <button className="text-[12.5px] text-ballpoint hover:underline" onClick={() => setEditing((v) => !v)}>
              {editing ? "Use organization weights" : "Adjust weights"}
            </button>
          </div>
        </div>
      )}
    </Sheet>
  );
}
