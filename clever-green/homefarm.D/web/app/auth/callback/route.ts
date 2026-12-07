import { redirectToPath } from "@/lib/http";
import { createClient } from "@/lib/supabase/server";

// Kakao -> Supabase -> here. Exchanges the one-time code for a session cookie.
// Always redirects to a fixed in-app path: no "next" parameter is accepted (no open redirect).
export async function GET(request: Request) {
  const { searchParams } = new URL(request.url);
  const code = searchParams.get("code");
  const error = searchParams.get("error");

  if (error) {
    const msg = error === "access_denied" ? "cancelled" : "failed";
    // Log the provider's reason without any code or token.
    console.error("login failed at step=provider error=%s code=%s", error, searchParams.get("error_code") ?? "");
    return redirectToPath(`/login?msg=${msg}`);
  }
  if (code) {
    const supabase = await createClient();
    const { error: exchangeError } = await supabase.auth.exchangeCodeForSession(code);
    if (!exchangeError) {
      return redirectToPath("/");
    }
    console.error("login failed at step=exchange status=%s", exchangeError.status ?? "unknown");
  }
  return redirectToPath("/login?msg=failed");
}
