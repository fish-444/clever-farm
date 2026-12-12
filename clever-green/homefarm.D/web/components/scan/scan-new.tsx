"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { ArchiveIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { kindOf } from "@/lib/scan/place";
import { addPhotoThisVisit, photosThisVisit } from "@/lib/scan/photo-session";
import { prewarm, type Warm } from "@/lib/scan/prewarm";
import { MAX_POTS, parsePots, scanInto } from "@/lib/scan/logic";
import { cn } from "@/lib/utils";
import { getRepository } from "@/lib/scan/repository";
import { useRepositoryMode } from "./demo-banner";
import { TopBar } from "./parts";
import { KindToggle, PlaceIcon, PlaceSheet } from "./place-sheet";
import { useShelfData } from "./use-shelf-data";

const FIXTURE_WAIT_MS = 2000;

type Step = "photo" | "analyzing" | "failed";
const WAKE_NOTE_MS = 3000;
const noSubscribe = () => () => {};
const EXAMPLE_PHOTO = "/demo/photos/shelf_example.jpg"; // scripts/sync-demo-assets.mjs

/** 사진 → 분석 중 (cancellable) → result, or the "server not reachable" state (D42). */
export function ScanNew({ greenhouseId, simulateFailure }: { greenhouseId: string; simulateFailure: boolean }) {
  const router = useRouter();
  const [step, setStep] = useState<Step>("photo");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const run = useRef<AbortController | null>(null); // the try "취소" stops
  const failNext = useRef(simulateFailure);
  // The photo of the last try: "분석 다시 시도" analyses the same photo (already saved), not an empty one.
  const lastPhoto = useRef<Blob | null>(null);
  // D99: optional "pots in this photo"; empty = the scan as before. Only flags a different count, never changes boxes.
  const [pots, setPots] = useState("");
  const badPots = pots.trim() !== "" && parsePots(pots) === null;
  const mode = useRepositoryMode();
  // Cloud Run sleeps when idle: wake it when this screen opens, once (D127).
  const warm = useRef<Warm | null>(null);
  const [waking, setWaking] = useState(false);
  useEffect(() => {
    if (mode === "backend" && !warm.current) warm.current = prewarm();
  }, [mode]);
  const back = `/greenhouses/${greenhouseId}`;
  const { data } = useShelfData(greenhouseId);
  const [picking, setPicking] = useState(false);
  const [hideTip, setHideTip] = useState(false);
  const gh = data?.greenhouse;
  const already = data?.active.length ?? 0;
  // sessionStorage: 0 on the server and in the first client render, then the real count (no hydration mismatch)
  const visit = useSyncExternalStore(noSubscribe, () => photosThisVisit(greenhouseId), () => 0);
  // D117: a place that already has plants, first photo of this visit -> the owner says what this photo is.
  const rescan = already > 0 && visit === 0;
  const [again, setAgain] = useState<"add" | "replace" | null>(null);
  const blocked = badPots || (rescan && again === null);
  // The first thing in the way, said in one line above the photo buttons; a tap on a greyed button goes to it.
  const blocker = rescan && again === null ? "위에서 하나를 고르면 찍을 수 있어요." : badPots ? "화분 수를 고치거나 비우면 찍을 수 있어요." : null;
  const ask = useRef<HTMLDivElement>(null);
  const potsBox = useRef<HTMLInputElement>(null);
  const [flash, setFlash] = useState(false);
  function showBlocker(e: React.MouseEvent) {
    if (!blocked) return;
    e.preventDefault();
    const el = rescan && again === null ? ask.current : potsBox.current;
    el?.scrollIntoView({ block: "center", behavior: "smooth" });
    (el?.querySelector("input") ?? el)?.focus({ preventScroll: true });
    setFlash(true);
    setTimeout(() => setFlash(false), 1200);
  }
  const off = "cursor-default border bg-accent text-muted-foreground"; // greyed as a whole, not by opacity
  // D117: first registration into a place -> confirm its kind here (old places were all saved as 선반).
  const firstTime = !!data && already === 0 && data.archived.length === 0 && data.scans.length === 0;

  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
    run.current?.abort();
  }, []);

  function analyze(photo: Blob | null) {
    if (blocked) return;
    lastPhoto.current = photo;
    setWaking(false);
    if (mode === "backend") {
      // Ask again at send time (the server may have gone back to sleep); no answer within WAKE_NOTE_MS = it is starting.
      const w = prewarm(undefined, undefined, () => setWaking(false));
      warm.current = w;
      setTimeout(() => {
        if (warm.current === w && !w.ready) setWaking(true);
      }, WAKE_NOTE_MS);
    }
    setStep("analyzing");
    const ctl = new AbortController();
    run.current = ctl;
    timer.current = setTimeout(async () => {
      if (failNext.current) {
        failNext.current = false; // dev demo: only the first try fails
        setStep("failed");
        return;
      }
      try {
        const old = rescan && again === "replace" ? (data?.active ?? []).map((p) => p.plant_id) : [];
        const { scanId, kept } = await scanInto(getRepository(), greenhouseId, photo, parsePots(pots), old, rescan && again === "add", ctl.signal);
        addPhotoThisVisit(greenhouseId);
        router.replace(`${back}/scan/${scanId}${kept ? `?kept=${kept}` : ""}`);
      } catch {
        if (!ctl.signal.aborted) setStep("failed"); // a cancelled try already went back to the photo step
      }
    }, FIXTURE_WAIT_MS);
  }

  // D129: the real app keeps the example button; the example photo goes through the real analysis like a picked one.
  async function tryExample() {
    if (mode !== "backend") return analyze(null);
    try {
      const r = await fetch(EXAMPLE_PHOTO);
      if (!r.ok) throw new Error(String(r.status));
      analyze(await r.blob());
    } catch {
      setStep("failed");
    }
  }

  function cancel() {
    if (timer.current) clearTimeout(timer.current);
    run.current?.abort();
    setStep("photo");
  }

  return (
    <>
      <TopBar title="식물장 스캔" back={back} />
      <div className="space-y-4 p-4">
        {step === "photo" && (
          <>
            {gh && (
              <div className="flex items-center gap-3 rounded-xl border bg-card px-3 py-2">
                <PlaceIcon kind={kindOf(gh)} />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm text-muted-foreground">어디에 둘까요?</span>
                  <b className="block truncate">{gh.name}</b>
                </span>
                <Button variant="outline" className="h-11" onClick={() => setPicking(true)}>
                  바꾸기
                </Button>
              </div>
            )}
            {!rescan && (already > 0 || visit > 0) && (
              <p className="text-sm text-muted-foreground">
                이 장소에 이미 {already}개 있어요{visit > 0 ? ` · 이번에 찍은 사진 ${visit}장` : ""}. 사진 가장자리에 걸친 식물은 확인 필요로 표시돼요.
              </p>
            )}
            {!hideTip && visit === 0 && (gh?.photos_per_scan ?? 0) >= 2 && (
              <p className="flex items-start gap-2 rounded-xl bg-info-soft px-3 py-2 text-info">
                <span className="flex-1">지난번엔 이 장소를 사진 {gh!.photos_per_scan}장으로 나눠 찍었어요.</span>
                <button type="button" className="min-h-11 text-sm underline" onClick={() => setHideTip(true)}>
                  닫기
                </button>
              </p>
            )}
            {firstTime && gh && (
              <div className="flex flex-col gap-1 text-sm">
                <b className="text-base">이 장소는 어떤 곳인가요?</b>
                <KindToggle name="kind-first" value={kindOf(gh)} onChange={(kind) => void getRepository().updateGreenhouse(gh.id, { kind }).catch(() => {})} />
                <span className="text-muted-foreground">고르면 바로 저장돼요. 장소 관리에서 바꿀 수 있어요.</span>
              </div>
            )}
            {rescan && (
              <div
                ref={ask}
                role="radiogroup"
                aria-labelledby="again-q"
                aria-describedby="again-sub"
                aria-required
                className={cn("flex scroll-mt-20 flex-col gap-2 rounded-xl text-sm transition-shadow", flash && again === null && "ring-3 ring-warn ring-offset-4 ring-offset-background")}
              >
                <div className="flex items-center gap-2">
                  <b id="again-q" className="flex-1 text-base">이번 사진은 어떤 사진인가요?</b>
                  <span className="rounded-full border border-warn/30 bg-warn-soft px-2 py-0.5 text-[13px] font-semibold text-warn">필수</span>
                </div>
                <span id="again-sub" className="text-muted-foreground">이 장소에 식물이 {already}개 있어요. 하나를 골라야 찍을 수 있어요.</span>
                {(["add", "replace"] as const).map((k) => (
                  // native radios: the arrow keys move between the two
                  <label key={k} className="flex min-h-14 cursor-pointer items-start gap-3 rounded-lg border bg-card px-3 py-3 has-checked:border-primary has-checked:bg-accent has-focus-visible:ring-3 has-focus-visible:ring-ring/50">
                    <input type="radio" name="again" value={k} checked={again === k} onChange={() => setAgain(k)} className="peer sr-only" />
                    <span aria-hidden className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full border-2 border-muted-foreground peer-checked:border-primary peer-checked:[&>span]:bg-primary">
                      <span className="size-2.5 rounded-full" />
                    </span>
                    {k === "add" ? (
                      <span className="flex flex-col">
                        <b className="text-base">새 식물만 더하기</b>
                        <span className="text-muted-foreground">있는 {already}개는 그대로 두고, 이번에 찾은 식물 중 확인한 것만 더해요.</span>
                        {/* D122: nothing matches a new photo to old plants (D106), so this line is the only guard */}
                        <span className="text-warn">이미 등록한 식물을 또 찍으면 두 번 등록돼요.</span>
                      </span>
                    ) : (
                      <span className="flex flex-col">
                        <b className="text-base">처음부터 다시 등록</b>
                        <span className="flex items-center gap-1 text-warn">
                          <ArchiveIcon aria-hidden className="size-4 shrink-0" />
                          있는 {already}개는 보관함으로 옮겨요.
                        </span>
                        <span className="text-muted-foreground">기록은 남고, 보관함에서 언제든 되살릴 수 있어요.</span>
                      </span>
                    )}
                  </label>
                ))}
              </div>
            )}
            <div className="space-y-3 rounded-2xl border bg-card p-3">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
                <label htmlFor="pots" className="font-semibold">사진 속 화분 수</label>
                <span className="rounded-full border px-2 py-0.5 text-[13px] text-muted-foreground">선택</span>
                <input
                  id="pots"
                  ref={potsBox}
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]*"
                  maxLength={2}
                  autoComplete="off"
                  value={pots}
                  onChange={(e) => setPots(e.target.value)}
                  aria-invalid={badPots}
                  aria-describedby="pots-help"
                  className={cn("ml-auto h-11 w-22 rounded-lg border bg-background px-3 text-base aria-invalid:border-2 aria-invalid:border-warn", flash && badPots && "ring-3 ring-warn")}
                />
                <span id="pots-help" className={cn("w-full", badPots ? "text-warn" : "text-muted-foreground")}>
                  {badPots ? `1부터 ${MAX_POTS}까지 숫자만 적어 주세요. 비워 두면 세지 않고 넘어가요.` : "적으면 찾은 수와 맞는지 알려 드려요. 비워 둬도 돼요."}
                </span>
              </div>
              <p className="text-sm text-info">정면에서 약간 위, 선반 한 칸 전체가 보이게</p>
              {blocker && <p id="photo-blocker" role="status" className="text-sm font-semibold text-warn">{blocker}</p>}
              <label
                aria-disabled={blocked || undefined}
                onClick={showBlocker}
                className={cn("flex h-14 items-center justify-center rounded-xl text-base font-semibold focus-within:ring-3 focus-within:ring-ring/50", blocked ? off : "cursor-pointer bg-primary text-primary-foreground")}
              >
                사진 찍기
                <input
                  type="file"
                  accept="image/*"
                  capture="environment"
                  className="sr-only"
                  aria-disabled={blocked || undefined}
                  aria-describedby={blocker ? "photo-blocker" : undefined}
                  onChange={(e) => e.target.files?.[0] && analyze(e.target.files[0])}
                />
              </label>
              <label
                aria-disabled={blocked || undefined}
                onClick={showBlocker}
                className={cn("flex h-12 items-center justify-center rounded-xl border text-base font-semibold focus-within:ring-3 focus-within:ring-ring/50", blocked ? off : "cursor-pointer bg-card")}
              >
                앨범에서 고르기
                <input type="file" accept="image/*" className="sr-only" aria-disabled={blocked || undefined} aria-describedby={blocker ? "photo-blocker" : undefined} onChange={(e) => e.target.files?.[0] && analyze(e.target.files[0])} />
              </label>
              <Button
                variant="outline"
                size="lg"
                aria-disabled={blocked || undefined}
                className={cn("h-12 w-full text-base", blocked ? off : "bg-card")}
                onClick={(e) => (blocked ? showBlocker(e) : tryExample())}
              >
                예시 사진으로 해 보기
              </Button>
            </div>
            <p className="text-sm text-muted-foreground">
              {mode === "backend"
                ? "고른 사진은 줄이고 위치 정보를 뺀 뒤 내 계정에 저장돼요. 예시 사진으로 해 보면 그 결과도 이 장소에 등록돼요."
                : "지금은 시연 모드예요: 어떤 사진을 골라도 예시 결과가 나와요. 고른 사진은 어디에도 올리지 않아요."}
            </p>
          </>
        )}
        {step === "analyzing" && (
          <div className="space-y-4 rounded-2xl border bg-card p-6 text-center" role="status" aria-live="polite">
            <div aria-hidden className="mx-auto size-10 animate-spin rounded-full border-4 border-accent border-t-primary" />
            <p className="text-lg font-bold">식물을 찾고 있어요…</p>
            <p className="text-sm text-muted-foreground">{waking ? "분석 서버를 준비하고 있어요. 조금 더 걸릴 수 있어요." : "실제 분석은 몇십 초 걸릴 수 있어요."}</p>
            <Button variant="outline" size="lg" className="h-12 w-full text-base" onClick={cancel}>
              취소
            </Button>
          </div>
        )}
        {step === "failed" && (
          <div className="space-y-3 rounded-2xl border bg-warn-soft p-5" role="alert">
            <p className="text-lg font-bold text-warn">분석 서버에 연결할 수 없어요 — 기록은 저장됩니다</p>
            <p className="text-sm text-warn">같은 사진으로 다시 시도할 수 있어요. 잠시 후 다시 시도해 주세요.</p>
            <Button size="lg" className="h-12 w-full text-base" onClick={() => analyze(lastPhoto.current)}>
              분석 다시 시도
            </Button>
            <Button variant="outline" size="lg" className="h-12 w-full text-base" onClick={() => router.push(back)}>
              온실로 돌아가기
            </Button>
          </div>
        )}
      </div>
      <PlaceSheet
        open={picking}
        onOpenChange={setPicking}
        current={greenhouseId}
        onPick={(id) => {
          setPicking(false);
          if (id !== greenhouseId) router.replace(`/greenhouses/${id}/scan/new`);
        }}
      />
    </>
  );
}
