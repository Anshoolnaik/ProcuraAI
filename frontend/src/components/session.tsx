"use client";

import { createContext, useContext, type ReactNode } from "react";
import useSWR from "swr";
import { fetcher } from "@/lib/api";
import type { Me } from "@/lib/types";

// The signed-in user and their permissions, loaded once for the whole app shell.
// The UI uses permissions only to decide what to show; the API enforces them.
//
// The provider always renders its children (Next.js validates every route segment for instant
// navigation, so layouts must not drop them). Pages wrap their content in <SessionGate>, which
// waits for the session inside the page segment itself.

const SessionContext = createContext<Me | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const { data: me } = useSWR<Me>("/auth/me", fetcher, { revalidateOnFocus: false });
  return <SessionContext.Provider value={me ?? null}>{children}</SessionContext.Provider>;
}

export function useOptionalSession(): Me | null {
  return useContext(SessionContext);
}

/** For components rendered inside <SessionGate>: the session is guaranteed to be loaded. */
export function useSession() {
  const me = useContext(SessionContext);
  if (!me) throw new Error("useSession must be used inside <SessionGate>");
  return { me, can: (p: string) => me.permissions.includes(p) };
}

export function SessionGate({ children }: { children: ReactNode }) {
  const me = useContext(SessionContext);
  if (!me) return <div className="py-10 text-[13px] text-faint">Loading your workspace…</div>;
  return <>{children}</>;
}
