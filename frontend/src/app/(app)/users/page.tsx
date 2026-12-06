"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import useSWR from "swr";
import { SessionGate, useSession } from "@/components/session";
import { Stamp } from "@/components/stamp";
import { Button, Empty, ErrorNote, Field, Input, Loading, PageHeader, Select, Sheet, Table, Td, Th } from "@/components/ui";
import { api, fetcher, qs } from "@/lib/api";
import { ROLE_LABELS } from "@/lib/format";
import type { Organization, UserAccount } from "@/lib/types";

// Roles an admin can give inside an organization. Super Admin is never assignable here.
const ORG_ROLES = ["employee", "procurement_manager", "approver", "org_admin"] as const;

const ROLE_HINTS: Record<string, string> = {
  employee: "Raises purchase requests",
  procurement_manager: "Reviews requests, manages suppliers and quotations, prepares POs",
  approver: "Approves requests, AI recommendations and POs",
  org_admin: "Manages users and settings; cannot approve purchases",
};

export default function UsersPage() {
  return <SessionGate><Suspense fallback={<Loading />}><Users /></Suspense></SessionGate>;
}

function Users() {
  const { me } = useSession();
  const isSuper = me.role === "super_admin";
  const { data: orgs } = useSWR<Organization[]>(isSuper ? "/organizations" : null, fetcher);
  const params = useSearchParams();
  const [pickedOrg, setPickedOrg] = useState<string>(params.get("org") ?? "");
  const orgId = isSuper ? pickedOrg || orgs?.[0]?.id || "" : me.org_id ?? "";
  const { data: users, mutate, error } = useSWR<UserAccount[]>(
    orgId ? `/users${qs({ org_id: isSuper ? orgId : undefined })}` : null, fetcher);

  const active = users?.filter((u) => u.is_active).length ?? 0;
  const orgName = isSuper ? orgs?.find((o) => o.id === orgId)?.name : me.organization?.name;

  return (
    <>
      <PageHeader eyebrow="Administration" title="Users"
        meta={<>
          {orgName && <span>{orgName}</span>}
          {users && <span>{active} active · {users.length - active} deactivated</span>}
        </>}
        actions={isSuper && orgs && (
          <Select aria-label="Organization" className="w-56" value={orgId} onChange={(e) => setPickedOrg(e.target.value)}>
            {orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
          </Select>
        )} />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0">
          {error && <ErrorNote>{error.message}</ErrorNote>}
          {!users && !error && <Loading />}
          {users?.length === 0 && <Empty title="No users yet">Add the first person with the form.</Empty>}
          {users && users.length > 0 && (
            <Sheet flush>
              <Table>
                <thead>
                  <tr><Th>Person</Th><Th>Role</Th><Th>Department</Th><Th>Status</Th><Th right>{""}</Th></tr>
                </thead>
                <tbody>
                  {users.map((u) => <UserRow key={u.id} user={u} self={u.id === me.id} onChanged={() => mutate()} />)}
                </tbody>
              </Table>
            </Sheet>
          )}
        </div>
        {orgId && <AddUser orgId={isSuper ? orgId : undefined} onAdded={() => mutate()} />}
      </div>
    </>
  );
}

function UserRow({ user, self, onChanged }: { user: UserAccount; self: boolean; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [resetting, setResetting] = useState(false);
  const [password, setPassword] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  async function update(json: Record<string, unknown>, done?: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api(`/users/${user.id}`, { method: "PATCH", json });
      if (done) setNotice(done);
      onChanged();
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not update the user.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  return (
    <tr className={`border-t border-rule-soft align-top ${user.is_active ? "" : "text-faint"}`}>
      <Td>
        <div className="font-medium text-ink">{user.full_name}{self && <span className="ml-2 text-[11px] font-normal text-faint">you</span>}</div>
        <div className="text-[12.5px] text-graphite">{user.email}</div>
        {resetting && (
          <form className="mt-2 flex flex-wrap items-center gap-2"
            onSubmit={async (e) => {
              e.preventDefault();
              if (await update({ password }, "Password changed. Share it with them securely.")) {
                setResetting(false);
                setPassword("");
              }
            }}>
            <Input type="password" required minLength={8} autoComplete="new-password" className="w-48"
              placeholder="New password (8+ characters)" value={password} onChange={(e) => setPassword(e.target.value)}
              aria-label={`New password for ${user.full_name}`} />
            <Button type="submit" disabled={busy}>Set password</Button>
            <Button type="button" variant="ghost" onClick={() => { setResetting(false); setPassword(""); }}>Cancel</Button>
          </form>
        )}
        {notice && <p className="mt-1 text-[12px] text-stamp-green">{notice}</p>}
        {error && <p className="mt-1 text-[12px] text-stamp-red">{error}</p>}
      </Td>
      <Td>
        {user.role === "super_admin" ? ROLE_LABELS[user.role] : (
          <Select aria-label={`Role of ${user.full_name}`} className="w-48" value={user.role} disabled={self || busy}
            title={self ? "You can't change your own role" : undefined}
            onChange={(e) => update({ role: e.target.value }, `Now ${ROLE_LABELS[e.target.value]}.`)}>
            {ORG_ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
          </Select>
        )}
      </Td>
      <Td>{user.department ?? "—"}</Td>
      <Td><Stamp status={user.is_active ? "active" : "inactive"} /></Td>
      <Td right>
        <div className="flex justify-end gap-1">
          {!resetting && <Button variant="ghost" onClick={() => setResetting(true)} disabled={busy}>Reset password</Button>}
          {!self && (
            user.is_active
              ? <Button variant="danger" disabled={busy} onClick={() => update({ is_active: false }, "Deactivated: they are signed out and can't sign in.")}>Deactivate</Button>
              : <Button disabled={busy} onClick={() => update({ is_active: true }, "Reactivated.")}>Reactivate</Button>
          )}
        </div>
      </Td>
    </tr>
  );
}

function AddUser({ orgId, onAdded }: { orgId?: string; onAdded: () => void }) {
  const blank = { full_name: "", email: "", department: "", role: "employee", password: "" };
  const [form, setForm] = useState(blank);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [added, setAdded] = useState<string | null>(null);
  const set = (k: keyof typeof blank) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setAdded(null);
    try {
      await api("/users", { method: "POST", json: { ...form, department: form.department || null, org_id: orgId } });
      setAdded(`${form.full_name} can now sign in as ${form.email}.`);
      setForm(blank);
      onAdded();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add the user.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet title="Add a person" className="xl:sticky xl:top-6 xl:self-start">
      <form onSubmit={submit} className="space-y-3">
        <Field label="Full name"><Input required minLength={2} value={form.full_name} onChange={set("full_name")} /></Field>
        <Field label="Work email"><Input required type="email" value={form.email} onChange={set("email")} /></Field>
        <Field label="Department (optional)"><Input value={form.department} onChange={set("department")} /></Field>
        <Field label="Role" hint={ROLE_HINTS[form.role]}>
          <Select value={form.role} onChange={set("role")}>
            {ORG_ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
          </Select>
        </Field>
        <Field label="Starting password" hint="At least 8 characters. Share it securely; you can reset it later.">
          <Input required type="password" minLength={8} autoComplete="new-password" value={form.password} onChange={set("password")} />
        </Field>
        {error && <ErrorNote>{error}</ErrorNote>}
        {added && <p className="text-[12.5px] text-stamp-green">{added}</p>}
        <Button type="submit" variant="primary" disabled={busy} className="w-full">{busy ? "Adding…" : "Add person"}</Button>
      </form>
    </Sheet>
  );
}
