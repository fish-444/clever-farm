"use client";

import Image from "next/image";
import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { field, sheetClass } from "@/components/scan/sheets";
import { clockTime } from "@/lib/records/calendar";
import { dateLabel } from "@/lib/records/dates";
import { RecordError } from "@/lib/records/memory";
import { getRecordsRepository } from "@/lib/records/repository";
import { KIND_LABEL, MEMO_MAX, WRITE_KINDS, type RecordInput, type RecordItem, type WriteKind } from "@/lib/records/types";
import type { Greenhouse, Plant } from "@/lib/scan/contract";
import { cn } from "@/lib/utils";

const SAVE_FAILED = "저장하지 못했어요 — 다시 시도";
const chip = "min-h-11 rounded-full border px-3.5 text-[15px] font-semibold aria-pressed:border-primary aria-pressed:bg-accent aria-pressed:text-accent-foreground";

function PlantChips({
  plants,
  value,
  onChange,
  single,
  allLabel,
  allMeansEvery,
}: {
  plants: Plant[];
  value: string[];
  onChange: (ids: string[]) => void;
  /** Photo records: one plant at most. */
  single?: boolean;
  allLabel: string;
  /** Watering has no "whole greenhouse" row: the first chip picks every plant instead of none. */
  allMeansEvery?: boolean;
}) {
  const every = plants.map((p) => p.plant_id);
  const allOn = allMeansEvery ? every.length > 0 && every.every((id) => value.includes(id)) : value.length === 0;
  return (
    <div role="group" aria-label="식물" className="flex flex-wrap gap-2">
      <button type="button" aria-pressed={allOn} className={chip} onClick={() => onChange(allMeansEvery && !allOn ? every : [])}>
        {allLabel}
      </button>
      {plants.map((p) => {
        const on = value.includes(p.plant_id);
        return (
          <button
            key={p.plant_id}
            type="button"
            aria-pressed={on}
            className={chip}
            onClick={() => onChange(single ? (on ? [] : [p.plant_id]) : on ? value.filter((x) => x !== p.plant_id) : [...value, p.plant_id])}
          >
            {p.name}
          </button>
        );
      })}
    </div>
  );
}

/** "+ 기록" and editing a record: the same sheet. What was typed stays when a save fails. */
export function RecordSheet({
  open,
  onOpenChange,
  greenhouses,
  plants,
  today,
  start,
  record,
  photoUrl,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  greenhouses: Greenhouse[];
  plants: Plant[];
  today: string;
  /** Values of a new record. */
  start: { greenhouseId: string; date: string; plantIds: string[] };
  /** Set = edit this record. */
  record?: RecordItem;
  photoUrl?: string;
}) {
  const [f, setF] = useState({
    kind: (record?.kind ?? "water") as WriteKind,
    greenhouseId: record?.greenhouse_id ?? start.greenhouseId,
    plantIds: record?.plant_ids ?? start.plantIds,
    date: record?.date ?? (start.date > today ? today : start.date),
    time: record?.time ?? "",
    memo: record?.memo ?? "",
    amount: record?.amount != null ? String(record.amount) : "",
    unit: record?.unit ?? "ml",
  });
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const preview = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);
  useEffect(() => () => void (preview && URL.revokeObjectURL(preview)), [preview]);

  // Plants of the chosen greenhouse; archived ones only when this record already names them.
  const choices = plants.filter((p) => p.greenhouse_id === f.greenhouseId && (p.status === "active" || f.plantIds.includes(p.plant_id)));
  const set = (patch: Partial<typeof f>) => {
    setProblem(null);
    setF((old) => ({ ...old, ...patch }));
  };

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setProblem(null);
    try {
      await work();
      onOpenChange(false);
    } catch (e) {
      setProblem(e instanceof RecordError ? e.message : SAVE_FAILED); // the sheet stays open with everything typed
    } finally {
      setBusy(false);
    }
  }

  const save = () =>
    run(() => {
      const amount = f.kind === "fertilizer" && f.amount.trim() !== "" ? Number(f.amount) : null;
      const input: RecordInput = {
        kind: f.kind,
        greenhouse_id: f.greenhouseId,
        plant_ids: f.plantIds.filter((id) => choices.some((p) => p.plant_id === id)),
        date: f.date,
        time: f.time || null,
        memo: f.memo,
        amount: amount !== null && Number.isNaN(amount) ? 0 : amount,
        unit: f.unit,
        file,
      };
      return getRecordsRepository().save(input, record);
    });

  const shown = preview ?? photoUrl;
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="bottom" className={sheetClass}>
        <SheetHeader className="pb-0">
          <SheetTitle className="text-lg font-bold">{record ? `${KIND_LABEL[record.kind]} 기록 고치기` : "기록 남기기"}</SheetTitle>
          <SheetDescription className="text-sm">{record ? dateLabel(record.date) : "물 준 날, 비료, 사진, 한 줄 코멘트를 날짜별로 남겨요."}</SheetDescription>
        </SheetHeader>
        <div className="space-y-4 px-4">
          {!record && (
            <div role="group" aria-label="종류" className="flex flex-wrap gap-2">
              {WRITE_KINDS.map((k) => (
                <button key={k} type="button" aria-pressed={f.kind === k} className={chip} onClick={() => set({ kind: k, plantIds: k === "photo" ? f.plantIds.slice(0, 1) : f.plantIds })}>
                  {KIND_LABEL[k]}
                </button>
              ))}
            </div>
          )}
          {!record && greenhouses.length > 1 && (
            <label className="block text-sm text-muted-foreground">
              온실
              <select className={field} value={f.greenhouseId} onChange={(e) => set({ greenhouseId: e.target.value, plantIds: [] })}>
                {greenhouses.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <div className="space-y-1.5">
            <p className="text-sm text-muted-foreground">
              식물 {f.kind === "photo" ? "(하나 또는 온실 전체)" : f.kind === "water" ? "(여러 개 고를 수 있어요)" : "(여러 개 또는 온실 전체)"}
            </p>
            <PlantChips
              plants={choices}
              value={f.plantIds}
              onChange={(plantIds) => set({ plantIds })}
              single={f.kind === "photo"}
              allLabel={f.kind === "water" ? "모든 식물" : "온실 전체"}
              allMeansEvery={f.kind === "water"}
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <label className="block text-sm text-muted-foreground">
              날짜
              <input type="date" className={field} value={f.date} max={today} onChange={(e) => set({ date: e.target.value })} />
            </label>
            <label className="block text-sm text-muted-foreground">
              시각 (선택)
              <input type="time" className={field} value={f.time} onChange={(e) => set({ time: e.target.value })} />
            </label>
          </div>
          {f.kind === "fertilizer" && (
            <div className="grid grid-cols-2 gap-2">
              <label className="block text-sm text-muted-foreground">
                양 (선택)
                <input type="number" inputMode="decimal" min="0" step="any" className={field} value={f.amount} onChange={(e) => set({ amount: e.target.value })} />
              </label>
              <label className="block text-sm text-muted-foreground">
                단위
                <input className={field} value={f.unit} maxLength={10} onChange={(e) => set({ unit: e.target.value })} />
              </label>
            </div>
          )}
          {f.kind === "photo" && (
            <div className="space-y-2">
              {shown && <Image src={shown} alt="고른 사진" width={320} height={240} unoptimized className="max-h-56 w-full rounded-xl object-contain" />}
              {!record && (
                <div className="grid grid-cols-2 gap-2">
                  {[
                    ["사진 찍기", true],
                    ["앨범에서 고르기", false],
                  ].map(([label, camera]) => (
                    <label key={String(label)} className="flex h-12 cursor-pointer items-center justify-center rounded-xl border bg-card text-base font-semibold focus-within:ring-3 focus-within:ring-ring/50">
                      {label}
                      <input
                        type="file"
                        accept="image/*"
                        capture={camera ? "environment" : undefined}
                        className="sr-only"
                        onChange={(e) => {
                          setProblem(null);
                          setFile(e.target.files?.[0] ?? null);
                        }}
                      />
                    </label>
                  ))}
                </div>
              )}
              <p className="text-[13px] text-muted-foreground">
                {record ? "사진은 바꿀 수 없어요. 다른 사진은 새 기록으로 남겨 주세요." : "올리기 전에 크기를 줄이고 위치 정보를 지워요."}
              </p>
            </div>
          )}
          <label className="block text-sm text-muted-foreground">
            {f.kind === "comment" ? "코멘트" : "메모 (선택)"}
            <textarea className={cn(field, "h-24 py-2")} value={f.memo} maxLength={MEMO_MAX} onChange={(e) => set({ memo: e.target.value })} />
          </label>
          {problem && (
            <p role="alert" className="rounded-lg bg-warn-soft px-3 py-2 font-semibold text-warn">
              {problem}
            </p>
          )}
          {confirmDelete && record ? (
            <div role="group" aria-label="지우기 확인" className="space-y-2 rounded-xl border p-3">
              <p className="font-semibold">이 기록을 휴지통으로 옮길까요?</p>
              <p className="text-sm text-muted-foreground">
                {record.kind === "photo" ? "사진 파일도 휴지통에서 완전히 지울 때까지 남아요. " : ""}기록 탭 아래 &quot;휴지통&quot; 에서 복원할 수 있어요.
              </p>
              <div className="grid grid-cols-2 gap-2">
                <Button variant="outline" size="lg" className="h-12 text-base" disabled={busy} onClick={() => setConfirmDelete(false)}>
                  취소
                </Button>
                <Button variant="destructive" size="lg" className="h-12 text-base" disabled={busy} onClick={() => run(() => getRecordsRepository().remove(record))}>
                  지우기
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex gap-2">
              {record && (
                <Button variant="outline" size="lg" className="h-12 px-5 text-base" disabled={busy} onClick={() => setConfirmDelete(true)}>
                  지우기
                </Button>
              )}
              <Button size="lg" className="h-12 flex-1 text-base" disabled={busy} onClick={save}>
                {busy ? "저장하는 중…" : problem === SAVE_FAILED ? "다시 시도" : "저장"}
              </Button>
            </div>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}

/** "오늘 물 줬어요": every plant is picked already, one tap confirms. Writes an ordinary watering record. */
export function WaterTodaySheet({
  open,
  onOpenChange,
  greenhouseId,
  plants,
  today,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  greenhouseId: string;
  plants: Plant[];
  today: string;
}) {
  const [ids, setIds] = useState(() => plants.map((p) => p.plant_id));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function save() {
    setBusy(true);
    setProblem(null);
    try {
      await getRecordsRepository().save({ kind: "water", greenhouse_id: greenhouseId, plant_ids: ids, date: today, time: clockTime(new Date()), memo: "", amount: null, unit: null });
      onOpenChange(false);
    } catch (e) {
      setProblem(e instanceof RecordError ? e.message : SAVE_FAILED);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="bottom" className={sheetClass}>
        <SheetHeader className="pb-0">
          <SheetTitle className="text-lg font-bold">오늘 물 줬어요</SheetTitle>
          <SheetDescription className="text-sm">{dateLabel(today)} · 물을 안 준 식물만 빼 주세요.</SheetDescription>
        </SheetHeader>
        <div className="space-y-4 px-4">
          <PlantChips plants={plants} value={ids} onChange={setIds} allLabel="모든 식물" allMeansEvery />
          {problem && (
            <p role="alert" className="rounded-lg bg-warn-soft px-3 py-2 font-semibold text-warn">
              {problem}
            </p>
          )}
          <Button size="lg" className="h-12 w-full text-base" disabled={busy || ids.length === 0} onClick={save}>
            {busy ? "저장하는 중…" : `${ids.length}개에 물 줬어요`}
          </Button>
        </div>
      </SheetContent>
    </Sheet>
  );
}
