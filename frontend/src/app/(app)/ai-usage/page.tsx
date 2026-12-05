"use client";

import { useState } from "react";
import useSWR from "swr";
import { SessionGate } from "@/components/session";
import { Button, Empty, ErrorNote, Loading, PageHeader, Select, Sheet, Table, Td, Th } from "@/components/ui";
import { api, fetcher } from "@/lib/api";
import { count, dateTime, duration, humanize, usd } from "@/lib/format";
import type { AIHealthCheck, AIUsage, AIUsageGroup } from "@/lib/types";

export default function AIUsagePage() {
  return <SessionGate><Usage /></SessionGate>;
}

function Usage() {
  const [days, setDays] = useState("30");
  const { data, error, mutate } = useSWR<AIUsage>(`/ai/usage?days=${days}`, fetcher);
  const [check, setCheck] = useState<AIHealthCheck | null>(null);
  const [checkError, setCheckError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  async function runCheck() {
    setChecking(true);
    setCheck(null);
    setCheckError(null);
    try {
      setCheck(await api<AIHealthCheck>("/ai/health-check", { method: "POST" }));
    } catch (e) {
      setCheckError(e instanceof Error ? e.message : "The check failed.");
    } finally {
      setChecking(false);
      mutate();
    }
  }

  const t = data?.totals;
  return (
    <>
      <PageHeader
        eyebrow="AI"
        title="AI usage"
        meta="Every AI call made for your organization: tokens, estimated cost, speed and failures. Document text and AI answers are never stored here."
        actions={<>
          <Select value={days} onChange={(e) => setDays(e.target.value)} className="w-auto" aria-label="Period">
            <option value="1">Last 24 hours</option><option value="7">Last 7 days</option>
            <option value="30">Last 30 days</option><option value="365">Last 12 months</option>
          </Select>
          <Button variant="primary" onClick={runCheck} disabled={checking}>{checking ? "Checking…" : "Run AI check"}</Button>
        </>}
      />

      {(check || checkError) && (
        <div className="mb-6">
          {checkError ? <ErrorNote>{checkError}</ErrorNote> : check && (
            <Sheet title="AI check passed">
              <p className="text-[13.5px]">{check.output.message}</p>
              <p className="figures mt-2 text-[12.5px] text-graphite">
                {check.model}{check.fallback_used ? " (fallback)" : ""} · {check.attempts} attempt{check.attempts === 1 ? "" : "s"} · {check.input_tokens + check.output_tokens} tokens · {duration(check.latency_ms)}
              </p>
            </Sheet>
          )}
        </div>
      )}

      {error && <ErrorNote>{error.message}</ErrorNote>}
      {!data ? <Loading /> : (
        <>
          <section aria-label="Totals" className="mb-6 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-rule bg-rule-soft sm:grid-cols-3 xl:grid-cols-6">
            {[
              ["AI requests", count(t!.requests), `${t!.failed} failed`],
              ["Success rate", t!.success_rate === null ? "—" : `${Math.round(t!.success_rate * 1000) / 10}%`, `${t!.retries} retries · ${t!.fallback_used} fallbacks`],
              ["Tokens", count(t!.total_tokens), `${count(t!.input_tokens)} in · ${count(t!.output_tokens)} out`],
              ["Estimated cost", usd(t!.estimated_cost_usd), "at list price (free tier used)"],
              ["Average time", duration(t!.avg_latency_ms), "successful calls"],
              ["95th percentile", duration(t!.p95_latency_ms), "slowest 5% take longer"],
            ].map(([label, value, note]) => (
              <div key={label} className="bg-sheet px-5 py-4">
                <div className="text-[11.5px] uppercase tracking-wider text-graphite">{label}</div>
                <div className="figures mt-1 text-[19px]">{value}</div>
                <div className="mt-0.5 text-[11.5px] text-faint">{note}</div>
              </div>
            ))}
          </section>

          <div className="mb-6 grid gap-6 lg:grid-cols-2">
            <GroupTable title="By task" rows={data.by_operation} label={humanize} />
            <GroupTable title="By model" rows={data.by_model} label={(k) => k} />
          </div>

          {data.errors.length > 0 && (
            <Sheet title="Failures by reason" className="mb-6">
              <ul className="flex flex-wrap gap-x-6 gap-y-1 text-[13px]">
                {data.errors.map((e) => <li key={e.error_type}>{humanize(e.error_type ?? "unknown")} <span className="figures text-graphite">{e.count}</span></li>)}
              </ul>
            </Sheet>
          )}

          <Sheet title="Recent calls" aside="Newest first · last 25" flush>
            {data.recent.length === 0 ? (
              <Empty title="No AI calls yet">Run an AI check, or process a document, to see calls here.</Empty>
            ) : (
              <Table>
                <thead><tr><Th>When</Th><Th>Task</Th><Th>Model</Th><Th>Result</Th><Th right>Attempts</Th><Th right>Tokens</Th><Th right>Cost</Th><Th right>Time</Th></tr></thead>
                <tbody>
                  {data.recent.map((r) => (
                    <tr key={r.id}>
                      <Td className="figures text-[12.5px] text-graphite">{dateTime(r.created_at)}</Td>
                      <Td>{humanize(r.operation)}</Td>
                      <Td className="figures text-[12.5px]">{r.model}{r.fallback_used && <span className="ml-1.5 text-stamp-amber">fallback</span>}</Td>
                      <Td className={r.status === "success" ? "text-stamp-green" : "text-stamp-red"}>
                        {r.status === "success" ? "Succeeded" : `Failed: ${humanize(r.error_type ?? "error")}`}
                      </Td>
                      <Td right className="figures">{r.attempts}</Td>
                      <Td right className="figures">{count(r.input_tokens + r.output_tokens)}</Td>
                      <Td right className="figures">{usd(r.estimated_cost_usd)}</Td>
                      <Td right className="figures">{duration(r.latency_ms)}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </Sheet>
        </>
      )}
    </>
  );
}

function GroupTable({ title, rows, label }: { title: string; rows: AIUsageGroup[]; label: (k: string) => string }) {
  return (
    <Sheet title={title} flush>
      {rows.length === 0 ? <Empty title="Nothing in this period" /> : (
        <Table>
          <thead><tr><Th>{title.replace("By ", "")}</Th><Th right>Calls</Th><Th right>Tokens</Th><Th right>Cost</Th><Th right>Avg time</Th></tr></thead>
          <tbody>
            {rows.map((g) => (
              <tr key={g.key}>
                <Td>{label(g.key)}{g.failed > 0 && <span className="ml-2 text-[12px] text-stamp-red">{g.failed} failed</span>}</Td>
                <Td right className="figures">{g.requests}</Td>
                <Td right className="figures">{count(g.total_tokens)}</Td>
                <Td right className="figures">{usd(g.estimated_cost_usd)}</Td>
                <Td right className="figures">{duration(g.avg_latency_ms)}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </Sheet>
  );
}
