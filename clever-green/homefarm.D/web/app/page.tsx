import Link from "next/link";
import { DemoGreenhouseLinks } from "@/components/scan/demo-banner";
import { APP_NAME } from "@/lib/app-config";
import { createClient } from "@/lib/supabase/server";

// Phase 1-C placeholder home: proves the session and the per-user database read work.
export default async function Home() {
  const supabase = await createClient();
  const { data: claims } = await supabase.auth.getClaims();
  const userId = typeof claims?.claims?.sub === "string" ? claims.claims.sub : null;
  const { data: profile } = userId
    ? await supabase.from("profiles").select("nickname").eq("user_id", userId).maybeSingle()
    : { data: null };
  const { count } = await supabase.from("workbenches").select("id", { count: "exact", head: true });

  return (
    <main
      className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center gap-4 px-4"
      style={{
        paddingTop: "max(1rem, env(safe-area-inset-top))",
        paddingBottom: "max(1rem, env(safe-area-inset-bottom))",
      }}
    >
      <h1 className="text-2xl font-semibold">{APP_NAME}</h1>
      <p>
        로그인: <strong>{profile?.nickname ?? "이름 없음"}</strong>
      </p>
      <p className="text-muted-foreground">내 온실 {count ?? 0}개. 화면을 준비하고 있어요.</p>
      <Link href="/account" className="text-sm text-muted-foreground underline">
        계정
      </Link>
      <DemoGreenhouseLinks />
      <form action="/auth/signout" method="post">
        <button type="submit" className="h-11 rounded-lg border px-4 text-sm">
          로그아웃
        </button>
      </form>
    </main>
  );
}
