"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useState, type ReactNode } from "react";
import { useOptionalSession } from "@/components/session";
import { ROLE_LABELS } from "@/lib/format";

// A link shows when the user holds any one of its permissions.
type NavItem = { href: string; label: string; anyOf: string[] };

// Navigation shows only what the signed-in role can use.
const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "Overview",
    items: [{ href: "/dashboard", label: "Dashboard", anyOf: ["pr:read_own", "pr:read_all"] }],
  },
  {
    group: "Purchasing",
    items: [
      { href: "/purchase-requests", label: "Purchase requests", anyOf: ["pr:read_own", "pr:read_all"] },
      { href: "/purchase-orders", label: "Purchase orders", anyOf: ["po:read"] },
      { href: "/suppliers", label: "Suppliers", anyOf: ["supplier:read"] },
    ],
  },
  {
    group: "AI",
    items: [
      { href: "/assistant", label: "Assistant", anyOf: ["supplier:read", "kb:query"] },
      { href: "/knowledge", label: "Knowledge base", anyOf: ["kb:query"] },
      { href: "/ai-usage", label: "AI usage", anyOf: ["ai_usage:read"] },
    ],
  },
  {
    group: "Administration",
    items: [
      { href: "/organizations", label: "Organizations", anyOf: ["org:manage"] },
      { href: "/users", label: "Users", anyOf: ["user:manage"] },
    ],
  },
];

export function AppShell({ children }: { children: ReactNode }) {
  const me = useOptionalSession();
  const can = (p: string) => me?.permissions.includes(p) ?? false;
  const [open, setOpen] = useState(false);

  async function signOut() {
    await fetch("/api/auth/logout", { method: "POST" });
    // Full reload on purpose: it discards every cached response from the previous user.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.href = "/login";
  }

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[232px_1fr]">
      {/* Mobile top bar */}
      <div className="flex items-center justify-between border-b border-rule bg-sheet px-4 py-3 lg:hidden">
        <Wordmark />
        <button
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          className="rounded-md border border-rule px-2.5 py-1 text-[13px]"
        >
          {open ? "Close" : "Menu"}
        </button>
      </div>

      <aside
        className={`${open ? "flex" : "hidden"} flex-col border-r border-rule bg-sheet lg:sticky lg:top-0 lg:flex lg:h-screen`}
      >
        <div className="hidden border-b border-rule-soft px-5 py-4 lg:block">
          <Wordmark />
        </div>
        <div className="border-b border-rule-soft px-5 py-3">
          <div className="text-[11px] uppercase tracking-wider text-faint">Organization</div>
          <div className="truncate text-[13.5px] font-medium">{me ? (me.organization?.name ?? "Platform") : "…"}</div>
        </div>
        {/* The active-link highlight reads the URL, so it renders inside Suspense; the fallback is
            the same list without a highlight. */}
        <Suspense fallback={<NavLinks can={can} pathname={null} onNavigate={() => setOpen(false)} />}>
          <ActiveNavLinks can={can} onNavigate={() => setOpen(false)} />
        </Suspense>
        <div className="border-t border-rule-soft px-5 py-4">
          <div className="truncate text-[13.5px] font-medium">{me?.full_name ?? "…"}</div>
          <div className="truncate text-[12px] text-graphite">{me ? ROLE_LABELS[me.role] : ""}</div>
          <button onClick={signOut} className="mt-2 text-[12.5px] text-ballpoint hover:underline">
            Sign out
          </button>
        </div>
      </aside>

      <main className="min-w-0 px-5 py-6 sm:px-8 lg:px-10 lg:py-8">
        <div className="mx-auto max-w-[1180px]">{children}</div>
      </main>
    </div>
  );
}

export function Wordmark() {
  return (
    <Link href="/dashboard" className="font-display text-[19px] font-bold tracking-[-0.02em] text-ink">
      Procura<span className="text-ballpoint">AI</span>
    </Link>
  );
}

function ActiveNavLinks(props: { can: (p: string) => boolean; onNavigate: () => void }) {
  return <NavLinks {...props} pathname={usePathname()} />;
}

function NavLinks({ can, pathname, onNavigate }: {
  can: (p: string) => boolean; pathname: string | null; onNavigate: () => void;
}) {
  return (
    <nav aria-label="Main" className="flex flex-1 flex-col gap-6 px-3 py-5">
      {NAV.map(({ group, items }) => {
        const visible = items.filter((i) => i.anyOf.some(can));
        if (!visible.length) return null;
        return (
          <div key={group}>
            <div className="mb-1.5 px-2 text-[11px] font-medium uppercase tracking-wider text-faint">{group}</div>
            <ul className="space-y-0.5">
              {visible.map((item) => {
                const active = !!pathname && (pathname === item.href || pathname.startsWith(`${item.href}/`));
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      onClick={onNavigate}
                      aria-current={active ? "page" : undefined}
                      className={`block rounded-md px-2 py-1.5 text-[13.5px] transition-colors ${
                        active ? "bg-ballpoint-wash font-medium text-ballpoint-deep" : "text-ink hover:bg-rule-soft"
                      }`}
                    >
                      {item.label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}
