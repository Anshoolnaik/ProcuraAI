"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { SessionGate } from "@/components/session";
import { Stamp } from "@/components/stamp";
import { Button, ErrorNote, Field, Input, Loading, PageHeader, Sheet, Table, Td, Th } from "@/components/ui";
import { api, fetcher } from "@/lib/api";
import { count, usd } from "@/lib/format";
import type { Organization, OrganizationMetrics } from "@/lib/types";

export default function OrganizationsPage() {
  return <SessionGate><Organizations /></SessionGate>;
}

function Organizations() {
  const { data: orgs, mutate, error } = useSWR<Organization[]>("/organizations", fetcher);
  const { data: metrics, mutate: refreshMetrics } = useSWR<OrganizationMetrics[]>("/organizations/metrics", fetcher);
  const byOrg = new Map(metrics?.map((m) => [m.org_id, m]));
  const [busy, setBusy] = useState<string | null>(null);
  const [rowError, setRowError] = useState<string | null>(null);

  async function setActive(org: Organization, is_active: boolean) {
    setBusy(org.id);
    setRowError(null);
    try {
      await api(`/organizations/${org.id}`, { method: "PATCH", json: { is_active } });
      await mutate();
    } catch (e) {
      setRowError(e instanceof Error ? e.message : "Could not update the organization.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <PageHeader eyebrow="Platform" title="Organizations"
        meta="Each organization's data is isolated. This view shows usage counts only, never their requests, quotations or documents." />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0 space-y-3">
          {error && <ErrorNote>{error.message}</ErrorNote>}
          {rowError && <ErrorNote>{rowError}</ErrorNote>}
          {!orgs && !error && <Loading />}
          {orgs && (
            <Sheet flush>
              <Table>
                <thead>
                  <tr>
                    <Th>Organization</Th><Th right>Users</Th><Th right>Requests</Th><Th right>Orders</Th>
                    <Th right>AI calls</Th><Th right>AI cost</Th><Th>Status</Th><Th right>{""}</Th>
                  </tr>
                </thead>
                <tbody>
                  {orgs.map((o) => {
                    const m = byOrg.get(o.id);
                    return (
                      <tr key={o.id} className="border-t border-rule-soft">
                        <Td>
                          <div className="font-medium">{o.name}</div>
                          <div className="font-mono text-[11.5px] text-faint">{o.slug} · {o.currency}</div>
                        </Td>
                        <Td right><span className="figures">{m ? `${m.active_users}/${m.users}` : "…"}</span></Td>
                        <Td right><span className="figures">{m ? count(m.purchase_requests) : "…"}</span></Td>
                        <Td right><span className="figures">{m ? count(m.purchase_orders) : "…"}</span></Td>
                        <Td right>
                          <span className="figures">{m ? count(m.ai_requests) : "…"}</span>
                          {m && m.ai_failed > 0 && <span className="block text-[11px] text-stamp-red">{m.ai_failed} failed</span>}
                        </Td>
                        <Td right><span className="figures">{m ? usd(m.ai_cost_usd) : "…"}</span></Td>
                        <Td><Stamp status={o.is_active === false ? "inactive" : "active"} /></Td>
                        <Td right>
                          <div className="flex justify-end gap-1">
                            <Link href={`/users?org=${o.id}`} className="px-2 py-1.5 text-[12.5px] text-ballpoint hover:underline">Users</Link>
                            {o.is_active === false
                              ? <Button disabled={busy === o.id} onClick={() => setActive(o, true)}>Reactivate</Button>
                              : <Button variant="danger" disabled={busy === o.id} onClick={() => setActive(o, false)}>Suspend</Button>}
                          </div>
                        </Td>
                      </tr>
                    );
                  })}
                </tbody>
              </Table>
            </Sheet>
          )}
          <p className="text-[12px] text-faint">Suspending an organization signs out all of its users at their next request; nothing is deleted.</p>
        </div>
        <AddOrganization onAdded={() => { mutate(); refreshMetrics(); }} />
      </div>
    </>
  );
}

function AddOrganization({ onAdded }: { onAdded: () => void }) {
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [added, setAdded] = useState<string | null>(null);
  const suggested = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setAdded(null);
    try {
      await api("/organizations", { method: "POST", json: { name, slug: slug || suggested, currency: "INR" } });
      setAdded(`${name} created. Next, add its first Organization Admin on the Users page.`);
      setName("");
      setSlug("");
      onAdded();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the organization.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet title="New organization" className="xl:sticky xl:top-6 xl:self-start">
      <form onSubmit={submit} className="space-y-3">
        <Field label="Name"><Input required minLength={2} value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Short name" hint="Lowercase letters, numbers and dashes. Used in URLs and exports.">
          <Input pattern="[a-z0-9-]+" minLength={2} value={slug} placeholder={suggested || "e.g. acme-foods"}
            onChange={(e) => setSlug(e.target.value)} className="font-mono" />
        </Field>
        {error && <ErrorNote>{error}</ErrorNote>}
        {added && <p className="text-[12.5px] text-stamp-green">{added}</p>}
        <Button type="submit" variant="primary" className="w-full" disabled={busy || name.trim().length < 2}>
          {busy ? "Creating…" : "Create organization"}
        </Button>
      </form>
    </Sheet>
  );
}
