// Helpers for route handlers that may run behind a reverse proxy (tunnel, hosting provider).
// Behind a proxy `request.url` shows the internal address (for example localhost), so redirects built from it
// send the browser to the wrong host. A relative Location is resolved by the browser against the address it used.

/** Redirect to a fixed in-app path. `path` must start with a single "/". */
export function redirectToPath(path: string, status: 303 | 307 = 307): Response {
  if (!path.startsWith("/") || path.startsWith("//")) {
    throw new Error("redirectToPath needs an in-app path");
  }
  return new Response(null, { status, headers: { Location: path } });
}

/** True when the request was sent by a page of this site (Origin host equals the host the browser used). */
export function isSameSite(request: Request): boolean {
  const origin = request.headers.get("origin");
  if (origin === null) return true; // non-browser client or same-origin GET: no Origin header to compare
  const host = request.headers.get("x-forwarded-host") ?? request.headers.get("host");
  try {
    return host !== null && new URL(origin).host === host;
  } catch {
    return false;
  }
}
