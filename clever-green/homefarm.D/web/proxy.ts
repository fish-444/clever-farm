import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";
import { SUPABASE_PUBLISHABLE_KEY, SUPABASE_URL, supabaseConfigured } from "@/lib/supabase/env";
import { DEMO_PATHS, demoEntryOpen } from "@/lib/demo-entry";

// Paths a signed-out visitor may open.
// The legal pages are open so a visitor can read them before signing in.
const PUBLIC_PATHS = ["/login", "/auth/callback", "/auth/signout", "/privacy", "/terms", "/data"];

// Runs before every page: refreshes the Supabase session cookie and sends signed-out visitors to /login.
export async function proxy(request: NextRequest) {
  const { pathname, searchParams } = request.nextUrl;

  // If Supabase fell back to the Site URL, the OAuth answer lands on "/": hand it to the callback route.
  if (pathname === "/" && (searchParams.has("code") || searchParams.has("error"))) {
    const url = request.nextUrl.clone();
    url.pathname = "/auth/callback";
    return NextResponse.redirect(url);
  }

  let response = NextResponse.next({ request });
  if (!supabaseConfigured) {
    return response;
  }

  const supabase = createServerClient(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, {
    cookies: {
      getAll() {
        return request.cookies.getAll();
      },
      setAll(cookiesToSet) {
        cookiesToSet.forEach(({ name, value }) => request.cookies.set(name, value));
        response = NextResponse.next({ request });
        cookiesToSet.forEach(({ name, value, options }) => response.cookies.set(name, value, options));
      },
    },
  });

  // getClaims() verifies the token and refreshes it when it has expired. Do not use getSession() here.
  const { data } = await supabase.auth.getClaims();
  const signedIn = typeof data?.claims?.sub === "string";

  const demo = demoEntryOpen(process.env.NODE_ENV, process.env.DEMO_OPEN_FIXTURE_ROUTES);
  const isPublic = [...PUBLIC_PATHS, ...(demo ? DEMO_PATHS : [])].some(
    (p) => pathname === p || pathname.startsWith(p + "/"),
  );
  let target: string | null = null;
  if (!signedIn && !isPublic) target = "/login";
  if (signedIn && pathname === "/login") target = "/";
  if (target === null) {
    return response;
  }

  const url = request.nextUrl.clone();
  url.pathname = target;
  url.search = "";
  const redirect = NextResponse.redirect(url);
  // Keep any refreshed session cookies on the redirect.
  response.cookies.getAll().forEach((cookie) => redirect.cookies.set(cookie));
  return redirect;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico)$).*)"],
};
