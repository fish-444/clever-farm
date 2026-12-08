"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import { MeasureLine } from "@/components/records/records-view";
import { usePhotoUrls, useRangeRecords, useRecordsVersion } from "@/components/records/use-records";
import { dateLabel, localDate } from "@/lib/records/dates";
import { RecordError } from "@/lib/records/memory";
import { getRecordsRepository } from "@/lib/records/repository";
import { cropLabel } from "@/lib/scan/crops";
import { placeLabel } from "@/lib/scan/logic";
import { cn } from "@/lib/utils";
import type { ShelfData } from "./use-shelf-data";

const chip = "inline-flex min-h-11 items-center gap-1 rounded-lg border bg-card px-3 text-sm font-medium aria-[current=true]:border-primary aria-[current=true]:bg-accent aria-[current=true]:text-accent-foreground";
// shortcut: reads every record of the greenhouse since this day, then keeps this plant's; page it when histories grow long
const SINCE = "2000-01-01";

/**
 * 분석 tab (D94): one plant, one photo -> the per-plant measurement (D78, D79), and that plant's past measurements.
 * The plant comes from the URL (?plant=), the same one the 식물 tab picks, so the two tabs lead to each other.
 */
export function AnalysisTab({ data, plantId }: { data: ShelfData; plantId?: string }) {
  const gh = data.greenhouse!;
  const base = `/greenhouses/${gh.id}`;
  const plants = [...data.active].sort((a, b) => (a.row ?? 99) - (b.row ?? 99) || (a.slot ?? 99) - (b.slot ?? 99));
  const plant = plants.find((p) => p.plant_id === plantId);

  return (
    <div className="space-y-3">
      <section className="space-y-2 rounded-2xl border bg-card p-3">
        <h2 className="text-base font-bold">분석할 식물</h2>
        {plants.length === 0 && <p className="text-muted-foreground">등록된 식물이 없어요. 먼저 식물장 스캔으로 등록해 주세요.</p>}
        <div className="flex flex-wrap gap-2">
          {plants.map((p) => (
            <Link key={p.plant_id} href={`${base}?tab=ana&plant=${p.plant_id}`} replace scroll={false} aria-current={p.plant_id === plantId} className={chip}>
              <span className="tabular-nums text-muted-foreground">{placeLabel(p.row, p.slot)}</span>
              {p.name}
            </Link>
          ))}
        </div>
      </section>
      {plant ? (
        <PlantAnalysis key={plant.plant_id} greenhouseId={gh.id} plantId={plant.plant_id} title={`${plant.name} ${placeLabel(plant.row, plant.slot)}`} crop={cropLabel(plant.crop)} base={base} />
      ) : (
        plants.length > 0 && <p className="rounded-2xl border bg-card p-6 text-center text-muted-foreground">위에서 식물을 고르면 사진 한 장으로 상태를 재요.</p>
      )}
    </div>
  );
}

function PlantAnalysis({ greenhouseId, plantId, title, crop, base }: { greenhouseId: string; plantId: string; title: string; crop: string; base: string }) {
  const [today] = useState(() => localDate(new Date()));
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ text: string; problem: boolean } | null>(null);
  const version = useRecordsVersion();
  const { records, error } = useRangeRecords({ greenhouseId }, SINCE, today, version);
  const mine = (records ?? [])
    .filter((r) => r.plant_ids.includes(plantId) && (r.kind === "analysis" || r.kind === "photo"))
    .sort((a, b) => b.date.localeCompare(a.date) || b.created_at.localeCompare(a.created_at));
  const urls = usePhotoUrls(mine);

  async function send(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setNote(null);
    try {
      await getRecordsRepository().save({ kind: "photo", greenhouse_id: greenhouseId, plant_ids: [plantId], date: today, time: null, memo: "", amount: null, unit: null, file });
      setNote({ text: "사진을 저장했어요. 잰 값은 잠시 뒤 아래에 보여요.", problem: false });
    } catch (e) {
      setNote({ text: e instanceof RecordError ? e.message : "저장하지 못했어요 — 다시 시도", problem: true });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <section className="space-y-3 rounded-2xl border bg-card p-3">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <h2 className="truncate text-base font-bold">{title}</h2>
            <p className="text-sm text-muted-foreground">{crop}</p>
          </div>
          <Link href={`${base}?tab=plants&plant=${plantId}`} className="inline-flex min-h-11 shrink-0 items-center rounded-lg border px-3 text-sm font-semibold">
            식물 탭에서 보기
          </Link>
        </div>
        <div className="grid grid-cols-2 gap-2">
          {(
            [
              ["사진 찍기", true],
              ["앨범에서 고르기", false],
            ] as const
          ).map(([label, camera]) => (
            <label
              key={label}
              className={cn(
                "flex h-12 cursor-pointer items-center justify-center rounded-xl border bg-card text-base font-semibold focus-within:ring-3 focus-within:ring-ring/50",
                busy && "pointer-events-none opacity-50",
              )}
            >
              {label}
              <input
                type="file"
                accept="image/*"
                capture={camera ? "environment" : undefined}
                className="sr-only"
                disabled={busy}
                onChange={(e) => {
                  void send(e.target.files?.[0]);
                  e.target.value = "";
                }}
              />
            </label>
          ))}
        </div>
        <p className="text-[13px] text-muted-foreground">이 식물만 나오게 찍어 주세요. 올리기 전에 크기를 줄이고 위치 정보를 지워요.</p>
        {busy && <p className="text-sm text-muted-foreground">올리는 중…</p>}
        {note && (
          <p role={note.problem ? "alert" : "status"} className={cn("rounded-lg px-3 py-2 text-sm", note.problem ? "bg-warn-soft text-warn" : "bg-muted")}>
            {note.text}
          </p>
        )}
      </section>
      <section className="rounded-2xl border bg-card px-3">
        <h2 className="pt-3 text-base font-bold">분석 기록</h2>
        {error && <p role="alert" className="py-3 text-warn">기록을 불러오지 못했어요.</p>}
        {records && mine.length === 0 && <p className="py-3 text-muted-foreground">아직 분석한 사진이 없어요.</p>}
        <ul>
          {mine.map((r) => (
            <li key={r.id} className="flex min-h-14 items-center gap-3 border-b py-3 last:border-b-0">
              <span className="min-w-0 flex-1">
                <span className="block font-semibold">
                  {dateLabel(r.date)} · {r.kind === "analysis" ? "잰 값" : "사진"}
                </span>
                {r.measure ? <MeasureLine m={r.measure} /> : <span className="block text-sm text-muted-foreground">{r.memo || "올린 사진"}</span>}
              </span>
              {r.photo && urls[r.photo] && <Image src={urls[r.photo]} alt="" width={56} height={56} unoptimized className="size-14 shrink-0 rounded-lg object-cover" />}
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
