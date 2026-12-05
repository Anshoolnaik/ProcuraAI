"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Wordmark } from "@/components/app-shell";
import { Stamp } from "@/components/stamp";
import { Button, ErrorNote, Field, Input } from "@/components/ui";

// Demo accounts from the seeder (fictional people, example.com domains).
const DEMO_ACCOUNTS = [
  { email: "procurement1@vantora.example.com", role: "Procurement Manager" },
  { email: "approver1@vantora.example.com", role: "Approver" },
  { email: "employee1@vantora.example.com", role: "Employee" },
  { email: "admin@vantora.example.com", role: "Organization Admin" },
];

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function signIn(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    setBusy(false);
    if (!res.ok) {
      setError(res.status === 401 ? "That email and password don't match an active account." : "Sign-in failed. Check that the API is running and try again.");
      return;
    }
    const next = params.get("next");
    router.replace(next && next.startsWith("/") ? next : "/dashboard");
    router.refresh();
  }

  return (
    <form onSubmit={signIn} className="space-y-4">
      <Field label="Work email">
        <Input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
      </Field>
      <Field label="Password">
        <Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      </Field>
      {error && <ErrorNote>{error}</ErrorNote>}
      <Button type="submit" variant="primary" className="w-full py-2" disabled={busy}>
        {busy ? "Signing in…" : "Sign in"}
      </Button>

      <div className="border-t border-rule-soft pt-4">
        <p className="mb-2 text-[12px] text-graphite">
          Demo accounts at Vantora Precision Works. Password for all: <span className="figures text-ink">Demo@1234</span>
        </p>
        <ul className="space-y-1">
          {DEMO_ACCOUNTS.map((a) => (
            <li key={a.email}>
              <button
                type="button"
                onClick={() => { setEmail(a.email); setPassword("Demo@1234"); }}
                className="flex w-full items-baseline justify-between gap-3 rounded px-2 py-1 text-left text-[12.5px] hover:bg-rule-soft"
              >
                <span className="figures truncate text-ink">{a.email}</span>
                <span className="shrink-0 text-graphite">{a.role}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </form>
  );
}

export default function LoginPage() {
  return (
    <div className="grid min-h-screen lg:grid-cols-[minmax(0,1fr)_480px]">
      <section className="relative hidden overflow-hidden border-r border-rule bg-sheet lg:flex lg:flex-col lg:justify-between lg:p-12">
        <Wordmark />
        <div className="max-w-[520px]">
          <p className="font-display text-[40px] font-bold leading-[1.08] tracking-[-0.02em]">
            Every purchase request, quotation and approval in one place.
          </p>
          <p className="mt-4 max-w-[440px] text-[15px] text-graphite">
            AI reads supplier quotations and checks them against your policies. Your team still makes
            every decision.
          </p>
          <div className="mt-10 flex flex-wrap items-center gap-5" aria-hidden>
            <Stamp status="submitted" large />
            <Stamp status="under_review" large />
            <Stamp status="approved" large animate />
          </div>
        </div>
        <p className="figures text-[11.5px] text-faint">Demo environment · fictional data only</p>
      </section>
      <section className="flex flex-col justify-center px-6 py-10 sm:px-12">
        <div className="mx-auto w-full max-w-[360px]">
          <div className="mb-8 lg:hidden"><Wordmark /></div>
          <h1 className="font-display text-[26px] font-bold">Sign in</h1>
          <p className="mb-6 mt-1 text-[13.5px] text-graphite">Use your organization account.</p>
          <Suspense>
            <LoginForm />
          </Suspense>
        </div>
      </section>
    </div>
  );
}
