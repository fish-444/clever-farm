import Link from "next/link";
import { DemoGreenhouseLinks, PlacesButton } from "@/components/scan/demo-banner";
import { registrationOnly } from "@/lib/release";

export default function GreenhousesPage() {
  return (
    <main className="space-y-3 p-4">
      <h1 className="text-lg font-bold">장소</h1>
      <DemoGreenhouseLinks />
      {!registrationOnly() && (
        <Link href="/records" className="flex min-h-12 items-center justify-center rounded-xl border bg-card font-semibold">
          전체 기록 보기
        </Link>
      )}
      <PlacesButton />
      {/* B3 (D90): account and sign-out moved here from the old placeholder home */}
      <div className="flex items-center justify-between pt-2 text-sm text-muted-foreground">
        <Link href="/account" className="inline-flex min-h-11 min-w-11 items-center justify-center px-2 underline">
          계정
        </Link>
        <form action="/auth/signout" method="post">
          <button type="submit" className="min-h-11 rounded-lg border px-4">
            로그아웃
          </button>
        </form>
      </div>
    </main>
  );
}
