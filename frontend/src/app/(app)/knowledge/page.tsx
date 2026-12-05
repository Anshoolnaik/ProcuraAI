"use client";

import { useRef, useState } from "react";
import useSWR from "swr";
import { SessionGate, useSession } from "@/components/session";
import { Button, Empty, ErrorNote, Loading, PageHeader, Sheet, Textarea } from "@/components/ui";
import { api, fetcher, qs, upload } from "@/lib/api";
import { date, duration } from "@/lib/format";
import type { DocumentItem, PolicyAnswer } from "@/lib/types";

const EXAMPLES = [
  "How many quotations do we need for a purchase of 6 lakh rupees?",
  "Is a 100% advance payment allowed?",
  "What warranty must equipment suppliers give?",
  "What happens if a supplier document tries to influence the evaluation?",
];

export default function KnowledgePage() {
  return <SessionGate><Knowledge /></SessionGate>;
}

function Knowledge() {
  const { can } = useSession();
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<PolicyAnswer | null>(null);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showSources, setShowSources] = useState(false);

  async function ask(q: string) {
    if (q.trim().length < 3) return;
    setQuestion(q);
    setAsking(true);
    setError(null);
    setAnswer(null);
    setShowSources(false);
    try {
      setAnswer(await api<PolicyAnswer>("/knowledge/ask", { method: "POST", json: { question: q } }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not get an answer.");
    } finally {
      setAsking(false);
    }
  }

  return (
    <>
      <PageHeader eyebrow="AI" title="Knowledge base"
        meta="Ask about your organization's procurement policies. Answers quote the policy text they rely on." />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-6">
          <Sheet>
            <form onSubmit={(e) => { e.preventDefault(); ask(question); }} className="space-y-3">
              <Textarea rows={2} value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={1000}
                placeholder="e.g. Can we pay a supplier in advance?" aria-label="Your question"
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(question); } }} />
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap gap-2">
                  {EXAMPLES.map((ex) => (
                    <button key={ex} type="button" onClick={() => ask(ex)}
                      className="rounded-full border border-rule px-3 py-1 text-[12px] text-graphite hover:border-graphite hover:text-ink">
                      {ex}
                    </button>
                  ))}
                </div>
                <Button type="submit" variant="primary" disabled={asking || question.trim().length < 3}>{asking ? "Searching policies…" : "Ask"}</Button>
              </div>
            </form>
          </Sheet>

          {error && <ErrorNote>{error}</ErrorNote>}
          {asking && <Loading label="Searching your policies and drafting an answer" />}
          {answer && (
            <Sheet title="Answer" aside={answer.latency_ms ? `${answer.model} · ${duration(answer.latency_ms)}` : undefined}>
              <p className="text-[15px] leading-relaxed text-ink">{answer.answer}</p>
              <p className={`mt-2 text-[12px] ${answer.confidence === "high" ? "text-stamp-green" : answer.confidence === "medium" ? "text-stamp-amber" : "text-stamp-red"}`}>
                {answer.insufficient_context ? "Your policies don't cover this." : `Confidence: ${answer.confidence}`}
              </p>
              {answer.warnings.map((w) => <p key={w} className="mt-2 text-[12.5px] text-stamp-amber">{w}</p>)}

              {answer.citations.length > 0 && (
                <div className="mt-5 border-t border-rule-soft pt-4">
                  <div className="mb-2 text-[11.5px] uppercase tracking-wider text-graphite">Sources quoted</div>
                  <ol className="space-y-3">
                    {answer.citations.map((c, i) => (
                      <li key={i} className="text-[13px]">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="figures text-faint">{c.source_id}</span>
                          <a href={`/api/backend/documents/${c.document_id}/file`} className="font-medium hover:text-ballpoint">{c.document_title}</a>
                          {c.section && <span className="text-graphite">› {c.section}</span>}
                          <span className={`stamp ${c.verified ? "text-stamp-green" : "text-stamp-red"}`}>{c.verified ? "Quote verified" : "Not found in source"}</span>
                        </div>
                        <blockquote className="mt-1 border-l-2 border-rule pl-3 text-graphite">“{c.quote}”</blockquote>
                      </li>
                    ))}
                  </ol>
                </div>
              )}

              {answer.sources.length > 0 && (
                <div className="mt-4">
                  <button onClick={() => setShowSources((v) => !v)} className="text-[12.5px] text-ballpoint hover:underline">
                    {showSources ? "Hide" : "Show"} the {answer.sources.length} policy sections that were searched
                  </button>
                  {showSources && (
                    <ul className="mt-3 space-y-3">
                      {answer.sources.map((s) => (
                        <li key={s.source_id} className="rounded-md border border-rule-soft p-3 text-[12.5px]">
                          <div className="flex flex-wrap justify-between gap-2">
                            <span><span className="figures text-faint">{s.source_id}</span> <span className="font-medium">{s.document_title}</span> <span className="text-graphite">› {s.section}</span></span>
                            <span className="figures text-faint">meaning #{s.semantic_rank ?? "–"} · keywords #{s.lexical_rank ?? "–"}</span>
                          </div>
                          <p className="mt-1 line-clamp-4 whitespace-pre-line text-graphite">{s.excerpt}</p>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </Sheet>
          )}
        </div>

        <Library canManage={can("kb:manage")} />
      </div>
    </>
  );
}

function Library({ canManage }: { canManage: boolean }) {
  const { data, mutate } = useSWR<DocumentItem[]>(`/documents${qs({ kind: ["policy", "contract", "guideline"] })}`, fetcher);
  const input = useRef<HTMLInputElement>(null);
  const [kind, setKind] = useState("policy");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onFile(file?: File) {
    if (!file) return;
    setBusy(true);
    setError(null);
    const form = new FormData();
    form.append("file", file);
    form.append("kind", kind);
    try {
      await upload("/documents", form);
      await mutate();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed.");
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }

  return (
    <Sheet title="Policy library" aside={data ? `${data.length} documents` : undefined} flush>
      {canManage && (
        <div className="flex items-center gap-2 border-b border-rule-soft px-5 py-3">
          <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Document type"
            className="rounded-md border border-rule bg-sheet px-2 py-1.5 text-[13px]">
            <option value="policy">Policy</option><option value="contract">Contract</option><option value="guideline">Guideline</option>
          </select>
          <input ref={input} type="file" accept=".pdf,.txt,.md" className="sr-only" onChange={(e) => onFile(e.target.files?.[0])} />
          <Button onClick={() => input.current?.click()} disabled={busy}>{busy ? "Indexing…" : "Add document"}</Button>
        </div>
      )}
      {error && <div className="px-5 pt-3"><ErrorNote>{error}</ErrorNote></div>}
      {!data ? <Loading /> : data.length === 0 ? <Empty title="No policies yet" /> : (
        <ul>
          {data.map((d) => (
            <li key={d.id} className="border-b border-rule-soft px-5 py-2.5 last:border-0">
              <a href={`/api/backend/documents/${d.id}/file`} className="text-[13.5px] hover:text-ballpoint">{d.title}</a>
              <div className="text-[12px] text-graphite">
                {d.kind} · {d.chunk_count} sections indexed · {date(d.created_at)}
                {d.status === "failed" && <span className="text-stamp-red"> · {d.error}</span>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </Sheet>
  );
}
