import { isSameSite, redirectToPath } from "@/lib/http";
import { createClient } from "@/lib/supabase/server";

// Ends our session only. The browser stays signed in to Kakao itself.
export async function POST(request: Request) {
  if (!isSameSite(request)) return new Response(null, { status: 403 }); // another site cannot sign the owner out
  const supabase = await createClient();
  await supabase.auth.signOut();
  return redirectToPath("/login?msg=logged_out", 303);
}
