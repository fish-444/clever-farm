// No imports on purpose: used by the repository switch and tested on its own.

/** Supabase keeps the session in a cookie named "sb-<project ref>-auth-token" (possibly split into .0, .1 ...). */
export function hasSessionCookie(cookie: string, supabaseUrl: string): boolean {
  let ref = "";
  try {
    ref = new URL(supabaseUrl).hostname.split(".")[0];
  } catch {
    return false;
  }
  // Exact name or a numbered chunk only: an unfinished login leaves "…-auth-token-code-verifier" behind.
  const name = `sb-${ref}-auth-token`;
  return cookie.split(";").some((c) => {
    const key = c.trim().split("=")[0];
    return key === name || (key.startsWith(`${name}.`) && /^\d+$/.test(key.slice(name.length + 1)));
  });
}
