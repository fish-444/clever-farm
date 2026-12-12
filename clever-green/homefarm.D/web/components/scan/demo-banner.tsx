"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { XIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { Greenhouse, Plant } from "@/lib/scan/contract";
import { lookOf } from "@/lib/scan/crops";
import { kindOf } from "@/lib/scan/place";
import { PlaceIcon, PlaceSheet } from "./place-sheet";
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
  const [list, setList] = useState<Greenhouse[] | null | "failed">(null);
  const mode = useRepositoryMode();
  useEffect(() => {
    const repo = getRepository();
    // a failed load is not "no places": that would invite making the same place again
    const load = () => repo.listGreenhouses().then((all) => setList(all.filter((g) => !g.archived_at)), () => setList("failed"));
    load();
    return repo.subscribe(load);
  }, []);
  if (!list) return null;
  if (list === "failed") return <p role="alert" className="rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">장소를 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.</p>;
  return (
    <nav aria-label="장소" className="grid gap-2">
      {list.map((g) => (
        <GreenhouseCard key={g.id} g={g} />
      ))}
      {mode === "backend" && list.length === 0 && (
        <p className="text-muted-foreground">아직 장소가 없어요. 아래 &quot;장소 관리&quot;에서 첫 장소를 만들어 주세요.</p>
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
        () => live && setPlants(null), // unknown count, not "비어 있음"
      );
    return () => {
      live = false;
    };
  }, [g.id]);
  return (
    <Link href={`/greenhouses/${g.id}`} className="block space-y-2 rounded-2xl border bg-card p-4">
      <span className="flex items-baseline justify-between gap-2">
        <span className="flex min-w-0 items-center gap-2">
          <PlaceIcon kind={kindOf(g)} />
          <span className="truncate text-base font-semibold">{g.name}</span>
        </span>
        <span className="shrink-0 text-sm text-muted-foreground tabular-nums">
          {plants ? (plants.length ? `식물 ${plants.length}` : "비어 있음") : ""}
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

/** "장소 관리" (D102): the place sheet from the home list; replaces the old "+ 온실 추가" form. */
export function PlacesButton() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="outline" className="h-12 w-full text-base font-semibold" onClick={() => setOpen(true)}>
        장소 관리
      </Button>
      <PlaceSheet open={open} onOpenChange={setOpen} />
    </>
  );
}
