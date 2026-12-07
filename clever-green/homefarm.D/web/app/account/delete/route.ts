import { NextResponse } from "next/server";
import { adminDeleteDeps, deletionConfigured } from "@/lib/account/admin-deps";
import { deleteAccount } from "@/lib/account/delete-account";
import { isSameSite, redirectToPath } from "@/lib/http";
import { createClient } from "@/lib/supabase/server";

// The word the user must type to confirm. Shown on the account page.
const CONFIRM_WORD = "탈퇴";

// Deletes the signed-in user's account: Kakao link, photos, rows (decision D48).
export async function POST(request: Request) {
  const back = (msg: string) => redirectToPath(`/account?msg=${msg}`, 303);

  // Only accept the form from our own pages.
  if (!isSameSite(request)) {
    return NextResponse.json({ detail: "잘못된 요청이에요" }, { status: 403 });
  }

  const supabase = await createClient();
  const { data } = await supabase.auth.getClaims();
  const userId = typeof data?.claims?.sub === "string" ? data.claims.sub : null;
  if (userId === null) {
    return redirectToPath("/login", 303);
  }

  const form = await request.formData();
  if (form.get("confirm") !== CONFIRM_WORD) {
    return back("confirm");
  }
  if (!deletionConfigured()) {
    return back("unavailable");
  }

  const result = await deleteAccount(adminDeleteDeps(), userId);
  if (!result.ok) {
    console.error("account deletion failed at step=%s", result.step);
    return back("failed");
  }

  // The user no longer exists; drop the local session cookies without calling the Auth server again.
  await supabase.auth.signOut({ scope: "local" });
  return redirectToPath("/login?msg=deleted", 303);
}
