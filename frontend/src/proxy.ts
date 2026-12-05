import { NextResponse, type NextRequest } from "next/server";

const TOKEN_COOKIE = "procura_token";

// Cheap routing guard: send signed-out visitors to /login and signed-in ones away from it.
// It only checks that a cookie exists; the API validates the token on every call.
export function proxy(request: NextRequest) {
  const signedIn = request.cookies.has(TOKEN_COOKIE);
  const { pathname } = request.nextUrl;
  if (pathname === "/login") {
    return signedIn ? NextResponse.redirect(new URL("/dashboard", request.url)) : NextResponse.next();
  }
  if (!signedIn) {
    const url = new URL("/login", request.url);
    if (pathname !== "/") url.searchParams.set("next", pathname);
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!api|_next/static|_next/image|favicon.ico).*)"],
};
