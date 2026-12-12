import { APP_NAME } from "@/lib/app-config";
import { LegalLinks } from "@/components/legal-page";
import { supabaseConfigured } from "@/lib/supabase/env";
import { KakaoButton } from "./kakao-button";

// Only these fixed messages are shown; any other "msg" value is ignored.
const MESSAGES: Record<string, string> = {
  cancelled: "로그인이 취소됐어요",
  failed: "로그인에 실패했어요. 다시 시도해 주세요",
  logged_out: "로그아웃했어요",
  deleted: "탈퇴했어요. 모든 기록과 사진을 지웠어요",
};

export default async function LoginPage({ searchParams }: PageProps<"/login">) {
  const { msg } = await searchParams;
  const message = typeof msg === "string" ? MESSAGES[msg] : undefined;

  return (
    <main
      className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center gap-6 px-4"
      style={{
        paddingTop: "max(1rem, env(safe-area-inset-top))",
        paddingBottom: "max(1rem, env(safe-area-inset-bottom))",
      }}
    >
      <div className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold">{APP_NAME}</h1>
        <p className="text-muted-foreground">식물 사진과 기록으로 상태를 살피고 돌봄을 도와요.</p>
      </div>
      {message && (
        <p role="status" className="rounded-lg border px-3 py-2 text-sm">
          {message}
        </p>
      )}
      {supabaseConfigured ? (
        <KakaoButton />
      ) : (
        <p className="text-sm text-destructive">로그인 설정이 없어요 (.env.local 을 확인해 주세요).</p>
      )}
      <p className="text-sm text-muted-foreground">닉네임만 사용해요.</p>
      <LegalLinks />
    </main>
  );
}
