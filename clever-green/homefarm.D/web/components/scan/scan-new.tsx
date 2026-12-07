"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { getRepository } from "@/lib/scan/repository";
import { useRepositoryMode } from "./demo-banner";
import { TopBar } from "./parts";

const FIXTURE_WAIT_MS = 2000;

type Step = "photo" | "analyzing" | "failed";

/** 사진 → 분석 중 (cancellable) → result, or the "server not reachable" state (D42). */
export function ScanNew({ greenhouseId, simulateFailure }: { greenhouseId: string; simulateFailure: boolean }) {
  const router = useRouter();
  const [step, setStep] = useState<Step>("photo");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const failNext = useRef(simulateFailure);
  // The photo of the last try: "분석 다시 시도" analyses the same photo (already saved), not an empty one.
  const lastPhoto = useRef<Blob | null>(null);
  const mode = useRepositoryMode();
  const back = `/greenhouses/${greenhouseId}`;

  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);

  function analyze(photo: Blob | null) {
    lastPhoto.current = photo;
    setStep("analyzing");
    timer.current = setTimeout(async () => {
      if (failNext.current) {
        failNext.current = false; // dev demo: only the first try fails
        setStep("failed");
        return;
      }
      try {
        const scanId = await getRepository().startScan(greenhouseId, photo);
        router.replace(`${back}/scan/${scanId}`);
      } catch {
        setStep("failed");
      }
    }, FIXTURE_WAIT_MS);
  }

  function cancel() {
    if (timer.current) clearTimeout(timer.current);
    setStep("photo");
  }

  return (
    <>
      <TopBar title="식물장 스캔" back={back} />
      <div className="space-y-4 p-4">
        {step === "photo" && (
          <>
            <p className="rounded-xl bg-info-soft px-3 py-2 text-info">
              <b>찍는 법</b> — 정면에서 약간 위, 선반 한 칸 전체, 화분 테두리가 보이게
            </p>
            <label className="flex h-14 cursor-pointer items-center justify-center rounded-xl bg-primary text-base font-semibold text-primary-foreground focus-within:ring-3 focus-within:ring-ring/50">
              사진 찍기
              <input
                type="file"
                accept="image/*"
                capture="environment"
                className="sr-only"
                onChange={(e) => e.target.files?.[0] && analyze(e.target.files[0])}
              />
            </label>
            <label className="flex h-12 cursor-pointer items-center justify-center rounded-xl border bg-card text-base font-semibold focus-within:ring-3 focus-within:ring-ring/50">
              앨범에서 고르기
              <input type="file" accept="image/*" className="sr-only" onChange={(e) => e.target.files?.[0] && analyze(e.target.files[0])} />
            </label>
            <Button variant="outline" size="lg" className="h-12 w-full text-base" onClick={() => analyze(null)}>
              예시 사진으로 해 보기
            </Button>
            <p className="text-sm text-muted-foreground">
              {mode === "backend"
                ? "고른 사진은 줄이고 위치 정보를 뺀 뒤 내 계정에 저장돼요. 지금은 시험용 분석이라 어떤 사진을 골라도 예시 결과가 나와요."
                : "지금은 시연 모드예요: 어떤 사진을 골라도 예시 결과가 나와요. 고른 사진은 어디에도 올리지 않아요."}
            </p>
          </>
        )}
        {step === "analyzing" && (
          <div className="space-y-4 rounded-2xl border bg-card p-6 text-center" role="status" aria-live="polite">
            <div aria-hidden className="mx-auto size-10 animate-spin rounded-full border-4 border-accent border-t-primary" />
            <p className="text-lg font-bold">식물을 찾고 있어요…</p>
            <p className="text-sm text-muted-foreground">실제 분석은 몇십 초 걸릴 수 있어요.</p>
            <Button variant="outline" size="lg" className="h-12 w-full text-base" onClick={cancel}>
              취소
            </Button>
          </div>
        )}
        {step === "failed" && (
          <div className="space-y-3 rounded-2xl border bg-warn-soft p-5" role="alert">
            <p className="text-lg font-bold text-warn">분석 서버에 연결할 수 없어요 — 기록은 저장됩니다</p>
            <p className="text-sm text-warn">분석 서버(개발 중에는 노트북)가 꺼져 있을 수 있어요. 잠시 뒤 다시 시도해 주세요.</p>
            <Button size="lg" className="h-12 w-full text-base" onClick={() => analyze(lastPhoto.current)}>
              분석 다시 시도
            </Button>
            <Button variant="outline" size="lg" className="h-12 w-full text-base" onClick={() => router.push(back)}>
              온실로 돌아가기
            </Button>
          </div>
        )}
      </div>
    </>
  );
}
