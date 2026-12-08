"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { XIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { Greenhouse, Plant } from "@/lib/scan/contract";
import { lookOf } from "@/lib/scan/crops";
import { ShapeThumb } from "./viewer-3d";
import { getRecordsRepository } from "@/lib/records/repository";
import { engineNotice } from "@/lib/scan/engine-notice";
import { getRepository } from "@/lib/scan/repository";

/** Which data the screens are on. Read after mount: the repository exists only in the browser. */
export function useRepositoryMode(): "fixture" | "backend" | null {
  const [mode, setMode] = useState<"fixture" | "backend" | null>(null);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- one read of a browser-only value after mount
  useEffect(() => setMode(getRepository().mode), []);
  return mode;
}

/** Engine notice of the newest scan of any greenhouse (backend only); null before the first scan. */
function useNewestEngineNotice(mode: "fixture" | "backend" | null): string | null {
  const [notice, setNotice] = useState<string | null>(null);
  useEffect(() => {
    if (mode !== "backend") return;
    let live = true;
    const r = getRepository();
    const read = async () => {
      const scans = (await Promise.all((await r.listGreenhouses()).map((g) => r.listScans(g.id)))).flat();
      const newest = scans.sort((a, b) => b.applied_at.localeCompare(a.applied_at))[0];
      if (live) setNotice(engineNotice(newest?.scan.engine));
    };
    void read().catch(() => undefined);
    const off = r.subscribe(() => void read().catch(() => undefined));
    return () => {
      live = false;
      off();
    };
  }, [mode]);
  return notice;
}

/**
 * One-line notice about the data in use. Fixture: everything is fake. Backend: records are real and saved; the
 * notice comes from the newest scan's `engine` (test stub or the real Alocasia models, D68), none before a scan.
 * It sits in the /greenhouses layout, so a dismiss lasts until the owner leaves that section.
 */
export function DemoBanner() {
  const [on, setOn] = useState(true);
  const mode = useRepositoryMode();
  const notice = useNewestEngineNotice(mode);
  if (!on || mode === null || (mode === "backend" && !notice)) return null;
  return (
    <div role="note" className="flex items-center gap-2 bg-warn-soft px-3 text-sm font-semibold text-warn">
      <span className="flex-1 py-2">
        {mode === "fixture" ? "데모 데이터 — 실제 분석 연결 전" : notice}
      </span>
      <button
        type="button"
        aria-label="안내 닫기"
        className="inline-flex size-11 items-center justify-center"
        onClick={() => setOn(false)}
      >
        <XIcon aria-hidden className="size-4" />
      </button>
    </div>
  );
}

/** Development-only corner: reset the demo state to the fixture's start. Only the fixture can be reset. */
export function DevReset() {
  const mode = useRepositoryMode();
  if (process.env.NODE_ENV !== "development" || mode !== "fixture") return null;
  return (
    <button
      type="button"
      data-dev-only
      className="fixed bottom-2 left-14 z-40 min-h-11 rounded-lg border border-dashed bg-card/90 px-3 text-[13px] text-muted-foreground"
      onClick={() => {
        if (!window.confirm("데모 데이터를 처음 상태로 되돌릴까요?")) return;
        void getRepository().reset?.();
        void getRecordsRepository().reset?.();
      }}
    >
      데모 초기화 (개발용)
    </button>
  );
}

/** Links to the greenhouses (home screen and /greenhouses). */
export function DemoGreenhouseLinks() {
  const [list, setList] = useState<Greenhouse[] | null>(null);
  const mode = useRepositoryMode();
  useEffect(() => {
    const repo = getRepository();
    const load = () => repo.listGreenhouses().then(setList, () => setList([]));
    load();
    return repo.subscribe(load);
  }, []);
  if (!list) return null;
  return (
    <nav aria-label="온실" className="grid gap-2">
      {list.map((g) => (
        <GreenhouseCard key={g.id} g={g} />
      ))}
      {mode === "fixture" && <p className="text-[13px] text-muted-foreground">데모 데이터 — 실제 분석 연결 전</p>}
      {mode === "backend" && list.length === 0 && (
        <p className="text-muted-foreground">아직 온실이 없어요. 아래에서 첫 온실을 만들어 주세요.</p>
      )}
    </nav>
  );
}

/** B3 (D90): a greenhouse card with its plant count and the shapes of up to 8 plants, so the list already looks like the shelf. */
function GreenhouseCard({ g }: { g: Greenhouse }) {
  const [plants, setPlants] = useState<Plant[] | null>(null);
  useEffect(() => {
    let live = true;
    getRepository()
      .listPlants(g.id)
      .then(
        (r) => live && setPlants(r.active),
        () => live && setPlants([]),
      );
    return () => {
      live = false;
    };
  }, [g.id]);
  return (
    <Link href={`/greenhouses/${g.id}`} className="block space-y-2 rounded-2xl border bg-card p-4">
      <span className="flex items-baseline justify-between gap-2">
        <span className="truncate text-base font-semibold">{g.name}</span>
        <span className="shrink-0 text-sm text-muted-foreground tabular-nums">
          {plants ? `식물 ${plants.length}` : ""} · {g.rows}줄 × {g.slots}칸
        </span>
      </span>
      {plants && plants.length > 0 && (
        <span aria-hidden className="flex gap-1">
          {plants.slice(0, 8).map((p) => (
            <ShapeThumb key={p.plant_id} shape={lookOf(p.crop).shape} size={32} />
          ))}
        </span>
      )}
    </Link>
  );
}

const LIGHTS = ["인공광", "창가", "둘 다"];
// Place grid of a new greenhouse (D64: 3 rows x 5 places, same as the demo; the owner can change it here).
const DEFAULT_ROWS = 3;
const DEFAULT_SLOTS = 5;
const MAX_GRID = 20;

/** Minimal "온실 추가" (D64): name, light, rows x places. Shown only on saved data; the demo has its own greenhouses. */
export function GreenhouseCreate() {
  const router = useRouter();
  const mode = useRepositoryMode();
  const [name, setName] = useState("");
  const [light, setLight] = useState(LIGHTS[0]);
  const [rows, setRows] = useState(DEFAULT_ROWS);
  const [slots, setSlots] = useState(DEFAULT_SLOTS);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  if (mode !== "backend") return null;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setFailed(false);
    try {
      const id = await getRepository().createGreenhouse({ name: name.trim(), light, rows, slots });
      router.push(`/greenhouses/${id}`);
    } catch {
      setBusy(false);
      setFailed(true);
    }
  }

  const numberField = (label: string, value: number, set: (n: number) => void) => (
    <label className="flex flex-1 flex-col gap-1 text-sm">
      {label}
      <input
        type="number"
        inputMode="numeric"
        min={1}
        max={MAX_GRID}
        required
        value={value}
        onChange={(e) => set(Math.min(MAX_GRID, Math.max(1, Number(e.target.value) || 1)))}
        className="h-11 rounded-lg border bg-card px-3 text-base"
      />
    </label>
  );

  return (
    // B3 (D90): adding a greenhouse is rare, so it stays folded under the list
    <details className="rounded-2xl border bg-card">
      <summary className="flex min-h-12 cursor-pointer items-center px-4 font-semibold">+ 온실 추가</summary>
    <form onSubmit={submit} className="space-y-3 border-t p-4">
      <label className="flex flex-col gap-1 text-sm">
        이름
        <input
          required
          maxLength={60}
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="예: 거실 선반"
          className="h-11 rounded-lg border bg-card px-3 text-base"
        />
      </label>
      <fieldset className="space-y-1">
        <legend className="text-sm">빛</legend>
        <div className="flex gap-2">
          {LIGHTS.map((l) => (
            <label
              key={l}
              className="flex min-h-11 flex-1 cursor-pointer items-center justify-center rounded-lg border px-2 text-sm has-checked:border-primary has-checked:bg-accent has-checked:font-semibold"
            >
              <input type="radio" name="light" value={l} checked={light === l} onChange={() => setLight(l)} className="sr-only" />
              {l}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="flex gap-3">
        {numberField("줄 수", rows, setRows)}
        {numberField("한 줄의 칸 수", slots, setSlots)}
      </div>
      <p className="text-[13px] text-muted-foreground">
        자리는 &quot;줄-칸&quot; 으로 불러요 (예: 1-3). 줄 1 이 앞쪽, 칸 1 이 왼쪽이에요.
      </p>
      {failed && (
        <p role="alert" className="text-sm text-destructive">
          온실을 만들지 못했어요. 잠시 뒤 다시 시도해 주세요.
        </p>
      )}
      <Button type="submit" size="lg" className="h-12 w-full text-base" disabled={busy}>
        {busy ? "만드는 중…" : "온실 만들기"}
      </Button>
    </form>
    </details>
  );
}
