"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";
import { SessionGate, useSession } from "@/components/session";
import { Stamp } from "@/components/stamp";
import { Button, ErrorNote, Field, Loading, PageHeader, Sheet, Table, Td, Textarea, Th } from "@/components/ui";
import { api, fetcher } from "@/lib/api";
import { dateTime, duration, money, percent } from "@/lib/format";
import type {
  ComparisonResult, PolicyCheckResult, PolicyResult, RecommendationResult, WorkflowRunDetail, WorkflowStep,
} from "@/lib/types";

export default function WorkflowPage() {
  return <SessionGate><Run /></SessionGate>;
}

const ACTIVE = ["queued", "running"];
const CRITERIA_LABEL: Record<string, string> = {
  cost: "Cost", delivery: "Delivery", payment_terms: "Payment", availability: "Availability", performance: "Track record",
};
const OUTCOME_STYLE: Record<string, string> = {
  pass: "text-stamp-green", fail: "text-stamp-red", warning: "text-stamp-amber", info: "text-ballpoint",
};

function Run() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const { data: run, error, mutate } = useSWR<WorkflowRunDetail>(`/workflows/${id}`, fetcher, {
    // Poll while the worker is busy; stop once the run waits for a person or finishes.
    refreshInterval: (d) => (d && ACTIVE.includes(d.status) ? 1500 : 0),
  });
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  if (error) return <ErrorNote>{error.status === 404 ? "This analysis doesn't exist or isn't visible to you." : error.message}</ErrorNote>;
  if (!run) return <Loading />;

  const step = (n: string) => run.steps.find((s) => s.name === n);
  const comp = step("compare")?.output as unknown as ComparisonResult | undefined;
  const pol = step("policy")?.output as unknown as PolicyResult | undefined;
  const rec = step("recommend")?.output as unknown as RecommendationResult | undefined;
  const extract = step("extract")?.output as { awaiting_review?: string[]; documents?: { title: string; extraction_id: string; status: string; injection_flagged: boolean }[] } | undefined;
  const fin = step("finalize")?.output as { purchase_order_id?: string; purchase_order_number?: string; note?: string } | undefined;

  async function act(path: string) {
    setBusy(true);
    setActionError(null);
    try {
      await mutate(await api<WorkflowRunDetail>(`/workflows/${run!.id}/${path}`, { method: "POST" }), { revalidate: false });
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Action failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        eyebrow={<Link href={`/purchase-requests/${run.purchase_request_id}`} className="hover:text-ink">Back to purchase request</Link>}
        title={<span className="flex flex-wrap items-center gap-x-4 gap-y-2">AI analysis <Stamp status={run.status} large /></span>}
        meta={<>
          <span>Started {dateTime(run.created_at)}</span>
          <span>Executed {run.executions} time{run.executions === 1 ? "" : "s"}</span>
          {ACTIVE.includes(run.status) && <span className="text-ballpoint">Working… this page updates on its own</span>}
        </>}
        actions={<>
          {run.status === "failed" && can("workflow:run") && <Button variant="primary" disabled={busy} onClick={() => act("resume")}>Retry from failed stage</Button>}
          {["queued", "waiting_review", "waiting_approval", "failed"].includes(run.status) && can("workflow:run") &&
            <Button variant="ghost" disabled={busy} onClick={() => act("cancel")}>Cancel analysis</Button>}
        </>}
      />
      {actionError && <div className="mb-4"><ErrorNote>{actionError}</ErrorNote></div>}

      <Pipeline steps={run.steps} />

      {run.status === "failed" && (
        <div className="mb-6"><ErrorNote>
          {run.error} Stages that already finished are kept; retrying runs only what failed and what comes after it.
        </ErrorNote></div>
      )}

      {run.status === "waiting_review" && extract && (
        <Sheet title="Check what the AI read before continuing" className="mb-6">
          <p className="mb-3 text-[13px] text-graphite">Confirm or reject each extracted quotation. The analysis continues from here; documents already read aren&apos;t read again.</p>
          <ul className="mb-4 space-y-1.5 text-[13.5px]">
            {extract.documents?.map((d) => (
              <li key={d.extraction_id} className="flex flex-wrap items-center gap-3">
                <Stamp status={d.status} />
                <Link href={`/extractions/${d.extraction_id}`} className="font-medium hover:text-ballpoint">{d.title}</Link>
                {d.injection_flagged && <span className="text-[12px] text-stamp-red">instructions detected</span>}
              </li>
            ))}
          </ul>
          {can("workflow:run") && <Button variant="primary" disabled={busy} onClick={() => act("resume")}>Continue analysis</Button>}
        </Sheet>
      )}

      {rec && <Recommendation rec={rec} run={run} comp={comp} pol={pol} onDecided={(r) => mutate(r, { revalidate: false })} />}

      {run.status === "completed" && (
        <Sheet title="Outcome" className="mb-6">
          <p className="text-[13.5px]">
            {run.result.outcome === "rejected" ? "The recommendation was rejected; no purchase order was prepared." : fin?.note}
            {fin?.purchase_order_id && <> <Link className="font-medium text-ballpoint hover:underline" href={`/purchase-orders/${fin.purchase_order_id}`}>Open {fin.purchase_order_number}</Link></>}
          </p>
          {run.decision && (
            <p className="mt-2 text-[12.5px] text-graphite">
              Decided by {run.decision.decided_by_name}, {dateTime(run.decision.decided_at)}{run.decision.overridden ? " · chose a different quotation than recommended" : ""}
              {run.decision.comment && <> · “{run.decision.comment}”</>}
            </p>
          )}
        </Sheet>
      )}

      {comp && <Scores comp={comp} pol={pol} recommendedId={rec?.recommended_quotation_id ?? null} />}
      {pol && <Policies pol={pol} quoteLabel={Object.fromEntries((comp?.candidates ?? []).map((c) => [c.quotation_id, `${money(c.total)}${c.reference ? ` (${c.reference})` : ""}`]))} />}
    </>
  );
}

function Pipeline({ steps }: { steps: WorkflowStep[] }) {
  const by = Object.fromEntries(steps.map((s) => [s.name, s]));
  const columns = [["validate"], ["extract"], ["compare", "policy"], ["recommend"], ["approval"], ["finalize"]];
  return (
    <section aria-label="Stages" className="mb-6 overflow-x-auto">
      <ol className="flex min-w-[760px] items-stretch gap-2">
        {columns.map((col, i) => (
          <li key={i} className="flex flex-1 flex-col gap-2">
            {col.map((n) => by[n] && (
              <div key={n} className={`rounded-lg border bg-sheet px-3 py-2.5 ${by[n].status === "running" ? "border-ballpoint" : by[n].status === "failed" ? "border-stamp-red/50" : "border-rule"}`}>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[12.5px] font-medium">{by[n].label}</span>
                  <Stamp status={by[n].status} />
                </div>
                <div className="figures mt-1 text-[11px] text-faint">
                  {by[n].attempts ? `${by[n].attempts} attempt${by[n].attempts > 1 ? "s" : ""}` : "not started"}
                  {by[n].duration_ms != null && ` · ${duration(by[n].duration_ms)}`}
                </div>
                {by[n].error && <p className="mt-1 text-[11.5px] text-stamp-red">{by[n].error}</p>}
              </div>
            ))}
          </li>
        ))}
      </ol>
      <p className="mt-2 text-[11.5px] text-faint">Scoring and policy checks run in parallel. Finished stages are stored and reused if the analysis is resumed.</p>
    </section>
  );
}

function Recommendation({ rec, run, comp, pol, onDecided }: {
  rec: RecommendationResult; run: WorkflowRunDetail; comp?: ComparisonResult; pol?: PolicyResult;
  onDecided: (r: WorkflowRunDetail) => void;
}) {
  const { can } = useSession();
  const compliant = new Set(pol?.compliant_quotation_ids ?? []);
  const approvable = (comp?.candidates ?? []).filter((c) => c.eligible && compliant.has(c.quotation_id));
  const [choice, setChoice] = useState(rec.recommended_quotation_id ?? "");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const deciding = run.status === "waiting_approval" && can("workflow:approve");
  const overriding = choice !== rec.recommended_quotation_id;

  async function decide(action: "approve" | "reject") {
    setBusy(true);
    setError(null);
    try {
      onDecided(await api<WorkflowRunDetail>(`/workflows/${run.id}/decision`, {
        method: "POST", json: { action, quotation_id: action === "approve" ? choice || null : null, comment: comment || null },
      }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not record the decision.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet title="Recommendation" className="mb-6" aside={rec.explanation_source === "ai" ? "Explanation written by AI from the scores" : "Explanation from template"}>
      {rec.supplier_name ? (
        <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1">
          <span className="font-display text-[22px] font-bold">{rec.supplier_name}</span>
          <span className="figures text-[15px]">{money(rec.total)}</span>
          <span className="figures text-[13px] text-graphite">score {rec.weighted_score}/100</span>
          {rec.estimated_savings && Number(rec.estimated_savings) > 0 && <span className="figures text-[13px] text-stamp-green">{money(rec.estimated_savings)} below the average quote</span>}
        </div>
      ) : <p className="font-medium text-stamp-red">No quotation can be recommended.</p>}
      <p className="mt-3 max-w-3xl text-[14px] leading-relaxed">{rec.explanation}</p>
      {rec.explanation_note && <p className="mt-1 text-[12px] text-stamp-amber">{rec.explanation_note}</p>}
      {rec.reasons.length > 0 && <ul className="mt-3 list-disc space-y-0.5 pl-5 text-[13px] text-graphite">{rec.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
      {rec.blockers.length > 0 && <div className="mt-3"><ErrorNote>{rec.blockers.join(" ")}</ErrorNote></div>}
      {rec.requires_director_approval && <p className="mt-2 text-[12.5px] text-ballpoint">This value also needs a Director&apos;s approval before the purchase order is issued.</p>}

      {deciding && (
        <div className="mt-5 border-t border-rule-soft pt-4">
          <div className="mb-2 text-[12px] font-medium text-graphite">Your decision</div>
          <div className="space-y-1.5">
            {approvable.map((c) => (
              <label key={c.quotation_id} className="flex items-center gap-2 text-[13.5px]">
                <input type="radio" name="choice" checked={choice === c.quotation_id} onChange={() => setChoice(c.quotation_id)} />
                {c.supplier_name} <span className="figures text-graphite">{c.reference ? `${c.reference} · ` : ""}{money(c.total)} · score {c.weighted_score}</span>
                {c.quotation_id === rec.recommended_quotation_id && <span className="text-[11.5px] text-stamp-green">recommended</span>}
              </label>
            ))}
          </div>
          <div className="mt-3 max-w-xl">
            <Field label={overriding || rec.blockers.length ? "Reason (required)" : "Comment (optional)"}
              hint="A reason is required to reject, to pick a different quotation, or to approve despite blockers.">
              <Textarea rows={2} value={comment} onChange={(e) => setComment(e.target.value)} maxLength={2000} />
            </Field>
          </div>
          {error && <div className="mt-3"><ErrorNote>{error}</ErrorNote></div>}
          <div className="mt-3 flex gap-2">
            <Button variant="primary" disabled={busy || !choice} onClick={() => decide("approve")}>
              {overriding ? "Approve selected quotation" : "Approve recommendation"}
            </Button>
            <Button variant="danger" disabled={busy} onClick={() => decide("reject")}>Reject</Button>
          </div>
        </div>
      )}
      {run.status === "waiting_approval" && !can("workflow:approve") && (
        <p className="mt-4 text-[12.5px] text-graphite">Waiting for an approver to accept or reject this recommendation.</p>
      )}
    </Sheet>
  );
}

function Scores({ comp, pol, recommendedId }: { comp: ComparisonResult; pol?: PolicyResult; recommendedId: string | null }) {
  const compliant = new Set(pol?.compliant_quotation_ids ?? []);
  const weights = Object.entries(comp.weights).map(([k, v]) => `${CRITERIA_LABEL[k] ?? k} ${percent(v)}`).join(" · ");
  return (
    <Sheet title="Supplier scores" aside={`Weights: ${weights}`} flush className="mb-6">
      <Table>
        <thead><tr>
          <Th>#</Th><Th>Supplier</Th><Th right>Total</Th><Th right>Score</Th><Th right>Delivery</Th><Th>Payment</Th><Th>Warranty</Th>
          {Object.keys(CRITERIA_LABEL).map((k) => <Th key={k} right>{CRITERIA_LABEL[k]}</Th>)}
          <Th>Status</Th>
        </tr></thead>
        <tbody>
          {comp.candidates.map((c) => {
            const ok = c.eligible && compliant.has(c.quotation_id);
            return (
              <tr key={c.quotation_id} className={c.quotation_id === recommendedId ? "bg-stamp-green/5" : ""}>
                <Td className="figures text-graphite">{c.rank}</Td>
                <Td className="min-w-[200px]">
                  <span className="font-medium">{c.supplier_name}</span>{c.reference && <span className="figures ml-1.5 text-[11.5px] text-faint">{c.reference}</span>}
                  {c.quotation_id === recommendedId && <span className="ml-2 text-[11px] text-stamp-green">recommended</span>}
                  {c.injection_flagged && <span className="block text-[11.5px] text-stamp-red">document tried to steer the AI</span>}
                  {[...c.disqualifications, ...c.notes].map((n) => <span key={n} className="block text-[11.5px] text-graphite">{n}</span>)}
                </Td>
                <Td right className="figures">{money(c.total)}</Td>
                <Td right className="figures font-semibold">{c.weighted_score}</Td>
                <Td right className="figures">{c.delivery_days != null ? `${c.delivery_days} d` : "—"}</Td>
                <Td className="max-w-[150px] text-[12.5px]"><span className="line-clamp-2" title={c.payment_terms ?? ""}>{c.payment_terms ?? "—"}</span></Td>
                <Td className="max-w-[150px] text-[12.5px]"><span className="line-clamp-2" title={c.warranty ?? ""}>{c.warranty ?? "—"}</span></Td>
                {Object.keys(CRITERIA_LABEL).map((k) => (
                  <Td key={k} right>
                    <div className="ml-auto h-1.5 w-14 overflow-hidden rounded-full bg-rule-soft" title={c.criteria[k]}>
                      <div className="h-full bg-ballpoint" style={{ width: `${Number(c.criteria[k]) * 100}%` }} />
                    </div>
                  </Td>
                ))}
                <Td>{ok ? <span className="stamp text-stamp-green">Eligible</span> : <span className="stamp text-stamp-red">Excluded</span>}</Td>
              </tr>
            );
          })}
        </tbody>
      </Table>
      <p className="px-5 py-3 text-[11.5px] text-faint">
        Scores are calculated by fixed rules from the quotation figures, not by AI. Each bar is 0–100% of the best value among these quotations.
      </p>
    </Sheet>
  );
}

function Policies({ pol, quoteLabel }: { pol: PolicyResult; quoteLabel?: Record<string, string> }) {
  // One group per quotation (a supplier can have several), plus the request-level rules.
  const groups = new Map<string, PolicyCheckResult[]>();
  const labels = new Map<string, string>();
  for (const c of pol.checks) {
    const key = c.quotation_id ?? "request";
    labels.set(key, c.supplier_name ? `${c.supplier_name}${quoteLabel?.[key] ? ` · ${quoteLabel[key]}` : ""}` : "Whole request");
    groups.set(key, [...(groups.get(key) ?? []), c]);
  }
  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <Sheet title="Policy checks" aside="Rules evaluated in code, each linked to your policy text">
        <div className="space-y-4">
          {[...groups.entries()].map(([key, checks]) => (
            <div key={key}>
              <div className="mb-1.5 text-[12.5px] font-semibold">{labels.get(key)}</div>
              <ul className="space-y-1.5">
                {checks.map((c, i) => (
                  <li key={i} className="text-[13px]">
                    <details>
                      <summary className="cursor-pointer list-none">
                        <span className={`mr-2 text-[11px] font-semibold uppercase tracking-wider ${OUTCOME_STYLE[c.outcome]}`}>{c.outcome}</span>
                        <span className="font-medium">{c.title}</span> <span className="text-graphite">— {c.detail}</span>
                      </summary>
                      {c.citation && (
                        <blockquote className="mt-1.5 border-l-2 border-rule pl-3 text-[12.5px] text-graphite">
                          <a href={`/api/backend/documents/${c.citation.document_id}/file`} className="font-medium text-ink hover:text-ballpoint">{c.citation.document_title}</a>
                          {c.citation.section && <> › {c.citation.section}</>}
                          <span className="mt-1 block whitespace-pre-line">{c.citation.excerpt.slice(0, 400)}</span>
                        </blockquote>
                      )}
                    </details>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Sheet>
      <Sheet title="AI review of quotation terms" aside="Each concern cites your policy; quotes are checked">
        {pol.ai_review_error && <p className="mb-3 text-[12.5px] text-stamp-amber">{pol.ai_review_error}</p>}
        {pol.ai_findings.length === 0 ? <p className="text-[13px] text-graphite">No additional concerns found in the quotation terms.</p> : (
          <ul className="space-y-3">
            {pol.ai_findings.map((f, i) => (
              <li key={i} className="text-[13px]">
                <div className="flex flex-wrap items-center gap-2">
                  <span className={`text-[11px] font-semibold uppercase tracking-wider ${f.severity === "high" ? "text-stamp-red" : f.severity === "medium" ? "text-stamp-amber" : "text-graphite"}`}>{f.severity}</span>
                  <span className="font-medium">{f.supplier_name}</span>
                  <span className={`stamp ${f.verified ? "text-stamp-green" : "text-stamp-red"}`}>{f.verified ? "Quote verified" : "Quote not found"}</span>
                </div>
                <p className="mt-0.5">{f.concern}</p>
                {f.quote && f.citation && (
                  <blockquote className="mt-1 border-l-2 border-rule pl-3 text-[12.5px] text-graphite">
                    “{f.quote}” — {f.citation.document_title}{f.citation.section ? ` › ${f.citation.section}` : ""}
                  </blockquote>
                )}
              </li>
            ))}
          </ul>
        )}
      </Sheet>
    </div>
  );
}


