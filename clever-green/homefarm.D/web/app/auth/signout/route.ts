import { redirectToPath } from "@/lib/http";
import { createClient } from "@/lib/supabase/server";

// Ends our session only. The browser stays signed in to Kakao itself.
export async function POST() {
  const supabase = await createClient();
  await supabase.auth.signOut();
  return redirectToPath("/login?msg=logged_out", 303);
}
