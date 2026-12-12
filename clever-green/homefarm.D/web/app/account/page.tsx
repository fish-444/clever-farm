import Link from "next/link";
import { ExportButton, RestoreButton } from "@/components/account-export";
import { deletionConfigured } from "@/lib/account/admin-deps";
import { LegalLinks } from "@/components/legal-page";

// Only these fixed messages are shown; any other "msg" value is ignored.
const MESSAGES: Record<string, string> = {
  confirm: "확인 글자가 달라요. 아래 칸에 '탈퇴' 를 입력해 주세요",
  unavailable: "지금은 탈퇴를 처리할 수 없어요 (서버 설정이 없어요). 기록은 그대로예요",
  failed: "탈퇴가 끝나지 않았어요. 다시 시도해 주세요",
};

export default async function AccountPage({ searchParams }: PageProps<"/account">) {
  const { msg } = await searchParams;
  const message = typeof msg === "string" ? MESSAGES[msg] : undefined;
  const available = deletionConfigured();

  return (
    <main
      className="mx-auto flex w-full max-w-md flex-1 flex-col gap-5 px-4"
      style={{
        paddingTop: "max(1.5rem, env(safe-area-inset-top))",
        paddingBottom: "max(1.5rem, env(safe-area-inset-bottom))",
      }}
    >
      <Link href="/greenhouses" className="inline-flex min-h-11 items-center text-sm text-muted-foreground">
        ← 온실
      </Link>
      <h1 className="text-2xl font-semibold">계정</h1>
      {message && (
        <p role="status" className="rounded-lg border px-3 py-2 text-sm">
          {message}
        </p>
      )}
      <section className="flex flex-col gap-3 rounded-xl border p-4">
        <h2 className="text-lg font-medium">내 데이터</h2>
        <ExportButton />
        <RestoreButton />
        <Link href="/records/trash" className="flex min-h-11 items-center text-sm underline">
          휴지통 — 지운 기록과 되돌린 스캔의 식물 되살리기
        </Link>
      </section>
      <section className="flex flex-col gap-3 rounded-xl border p-4">
        <h2 className="text-lg font-medium">회원 탈퇴</h2>
        <p className="text-sm">
          탈퇴하면 온실, 식물, 사진, 기록이 휴지통에 있는 것까지 <strong>모두 바로 지워지고 되돌릴 수 없어요.</strong> 남겨 두려면 먼저 &quot;내 데이터 내려받기&quot; 를 하세요. 카카오 연결도 끊어요.
        </p>
        {available ? (
          <form action="/account/delete" method="post" className="flex flex-col gap-3">
            <label className="flex flex-col gap-1 text-sm">
              확인을 위해 &apos;탈퇴&apos; 를 입력해 주세요
              <input
                name="confirm"
                required
                autoComplete="off"
                className="h-11 rounded-lg border px-3 text-base"
              />
            </label>
            <button type="submit" className="h-11 rounded-lg bg-destructive px-4 text-sm font-medium text-white">
              모든 기록을 지우고 탈퇴
            </button>
          </form>
        ) : (
          <p className="text-sm text-muted-foreground">지금은 탈퇴를 처리할 수 없어요 (서버 설정이 없어요).</p>
        )}
      </section>
      <LegalLinks />
    </main>
  );
}
