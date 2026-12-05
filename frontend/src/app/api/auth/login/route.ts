import { cookies } from "next/headers";
import { API_URL, TOKEN_COOKIE } from "@/lib/server-config";

// Exchanges credentials for a JWT and stores it in an httpOnly cookie, so page scripts can never
// read the token (an XSS bug could not steal it).
export async function POST(request: Request) {
  const body = await request.text();
  const res = await fetch(`${API_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body,
    cache: "no-store",
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    return Response.json(data, { status: res.status });
  }
  (await cookies()).set(TOKEN_COOKIE, data.access_token, {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: 60 * 60 * 8,
  });
  return Response.json({ ok: true });
}
