"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import useSWR from "swr";
import { useSession } from "@/components/session";
import { Stamp } from "@/components/stamp";
import { Button, Empty, ErrorNote, Loading, Sheet } from "@/components/ui";
import { api, fetcher, qs, upload } from "@/lib/api";
import { dateTime } from "@/lib/format";
import type { DocumentItem, Extraction } from "@/lib/types";

const KIND_LABEL: Record<string, string> = {
  quotation: "Supplier quotation", supporting: "Supporting document", policy: "Policy",
  contract: "Contract", guideline: "Guideline",
};

function size(bytes: number) {
  return bytes < 1024 ? `${bytes} B` : bytes < 1048576 ? `${Math.round(bytes / 1024)} KB` : `${(bytes / 1048576).toFixed(1)} MB`;
}

/** Documents attached to a purchase request: upload, injection warnings, and AI extraction. */
export function DocumentsPanel({ purchaseRequestId, canAddQuotes }: {
  purchaseRequestId: string; canAddQuotes: boolean;
}) {
  const { can } = useSession();
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const { data, mutate } = useSWR<DocumentItem[]>(`/documents${qs({ purchase_request_id: purchaseRequestId })}`, fetcher);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const kind = canAddQuotes ? "quotation" : "supporting";
  const canUpload = canAddQuotes || can("document:upload");

  async function onFile(file: File | undefined) {
    if (!file) return;
    setError(null);
    setBusy("upload");
    const form = new FormData();
    form.append("file", file);
    form.append("kind", kind);
    form.append("purchase_request_id", purchaseRequestId);
    try {
      await upload("/documents", form);
      await mutate();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed.");
    } finally {
      setBusy(null);
      if (input.current) input.current.value = "";
    }
  }

  async function extract(doc: DocumentItem) {
    setError(null);
    setBusy(doc.id);
    try {
      const ex = await api<Extraction>(`/documents/${doc.id}/extract`, { method: "POST" });
      if (ex.status === "failed") {
        setError(`AI extraction of “${doc.title}” failed: ${ex.error}`);
        await mutate();
      } else {
        router.push(`/extractions/${ex.id}`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Extraction failed.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <Sheet title="Documents" flush aside={canUpload && (
      <>
        <input ref={input} type="file" accept=".pdf,.txt,.md" className="sr-only" id="doc-upload"
          onChange={(e) => onFile(e.target.files?.[0])} />
        <Button onClick={() => input.current?.click()} disabled={busy !== null}>
          {busy === "upload" ? "Uploading…" : canAddQuotes ? "Upload quotation" : "Upload document"}
        </Button>
      </>
    )}>
      {error && <div className="px-5 pt-4"><ErrorNote>{error}</ErrorNote></div>}
      {!data ? <Loading /> : data.length === 0 ? (
        <Empty title="No documents yet">
          {canAddQuotes ? "Upload supplier quotations (PDF, TXT or Markdown). AI reads them and you review what it found." : "Attach specifications or other supporting files."}
        </Empty>
      ) : (
        <ul>
          {data.map((doc) => (
            <li key={doc.id} className="flex flex-wrap items-center justify-between gap-3 border-b border-rule-soft px-5 py-3 last:border-0">
              <div className="min-w-0">
                <a href={`/api/backend/documents/${doc.id}/file`} className="font-medium text-ink hover:text-ballpoint">{doc.title}</a>
                <div className="text-[12.5px] text-graphite">
                  {KIND_LABEL[doc.kind]} · {size(doc.size_bytes)}{doc.page_count ? ` · ${doc.page_count} page${doc.page_count > 1 ? "s" : ""}` : ""} · {doc.uploaded_by.full_name}, {dateTime(doc.created_at)}
                </div>
                {doc.injection_findings.length > 0 && (
                  <p className="mt-1.5 flex items-start gap-2 text-[12.5px] text-stamp-red">
                    <span className="stamp text-stamp-red">Instructions detected</span>
                    <span>This document contains text aimed at AI or evaluators. It will be treated as data and ignored.</span>
                  </p>
                )}
              </div>
              {doc.kind === "quotation" && (
                <div className="flex items-center gap-3">
                  {doc.latest_extraction_status && <Stamp status={doc.latest_extraction_status} />}
                  {doc.latest_extraction_id && doc.latest_extraction_status !== "failed" ? (
                    <Link href={`/extractions/${doc.latest_extraction_id}`} className="text-[13px] font-medium text-ballpoint hover:underline">
                      {doc.latest_extraction_status === "needs_review" ? "Review extraction" : "View extraction"}
                    </Link>
                  ) : canAddQuotes && (
                    <Button variant="primary" onClick={() => extract(doc)} disabled={busy !== null}>
                      {busy === doc.id ? "Reading with AI…" : doc.latest_extraction_status === "failed" ? "Retry extraction" : "Extract with AI"}
                    </Button>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </Sheet>
  );
}
