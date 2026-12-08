"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { DropletIcon, PlusIcon, XIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { dayMarks, filterRecords, groupTimeline, NO_FILTER, recordText, sortDay, type Filter } from "@/lib/records/calendar";
import { addDays, dateLabel, daysBetween, localDate, monthEnd, monthOf, monthStart, shiftMonth } from "@/lib/records/dates";
import { waterLog } from "@/lib/records/memory";
import type { MeasureView } from "@/lib/records/measure";
import { KIND_LABEL, MARK_OF, MARKS, type Mark, type RecordItem } from "@/lib/records/types";
import { dueFor, PROVISIONAL_LABEL, upcoming } from "@/lib/records/watering";
import type { Greenhouse, Plant } from "@/lib/scan/contract";
import { usesAlocasiaProfile } from "@/lib/scan/crops";
import { cn } from "@/lib/utils";
import { CalendarGrid } from "./calendar-grid";
import { RecordSheet, WaterTodaySheet } from "./record-sheet";
import { useLastWaterings, usePhotoUrls, useRangeRecords, useRecordsContext, useRecordsVersion, useTimeline } from "./use-records";

/** Which view was open last, per device. */
const VIEW_KEY = "clever-green-records-view";
// watering knows only the alocasia profile; every other crop gets a due date from its own interval (D83 choice 3)
const CROP_IDS = ["alocasia", "none"];
const ICON = Object.fromEntries(MARKS.map((m) => [m.id, m.icon])) as Record<Mark, (typeof MARKS)[number]["icon"]>;
const chip = "inline-flex min-h-11 items-center gap-1 rounded-lg border bg-card px-3 text-sm font-medium transition-colors aria-pressed:border-primary aria-pressed:bg-accent aria-pressed:text-accent-foreground";

type View = "calendar" | "list";

function readView(): View {
  try {
    return window.localStorage.getItem(VIEW_KEY) === "list" ? "list" : "calendar";
  } catch {
    return "calendar";
  }
}

/**
 * The 기록 tab of one greenhouse, and "전체 기록" when greenhouseId is null (same component, one more filter).
 * Rendered only in the browser, after the data hooks of the parent have loaded.
 */
export function RecordsView({ greenhouseId, plantId }: { greenhouseId: string | null; plantId?: string }) {
  const ctx = useRecordsContext(greenhouseId);
  if (ctx.error) return <p className="p-4">기록을 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.</p>;
  if (!ctx.data) return <p className="p-4 text-muted-foreground">불러오는 중…</p>;
  if (ctx.data.greenhouses.length === 0) return <p className="rounded-2xl border bg-card p-6 text-center text-muted-foreground">온실을 먼저 만들어 주세요.</p>;
  return <Records greenhouseId={greenhouseId} plantId={plantId} greenhouses={ctx.data.greenhouses} plants={ctx.data.plants} care={ctx.data.care} />;
}

function Records({
  greenhouseId,
  plantId,
  greenhouses,
  plants,
  care,
}: {
  greenhouseId: string | null;
  plantId?: string;
  greenhouses: Greenhouse[];
  plants: Plant[];
  care: Record<string, { soil: string | null; water_interval_days: number | null }>;
}) {
  const [today] = useState(() => localDate(new Date()));
  const [view, setView] = useState<View>(readView);
  const [ym, setYm] = useState(() => monthOf(today));
  const [selected, setSelected] = useState(today);
  const [filter, setFilter] = useState<Filter>(() => ({ ...NO_FILTER, plantIds: plantId && plants.some((p) => p.plant_id === plantId) ? [plantId] : [] }));
  const [panel, setPanel] = useState<null | "plant" | "kind" | "greenhouse">(null);
  const [sheet, setSheet] = useState<{ open: boolean; n: number; record?: RecordItem }>({ open: false, n: 0 });
  const [water, setWater] = useState({ open: false, n: 0 });

  const scope = useMemo(() => ({ greenhouseId }), [greenhouseId]);
  const version = useRecordsVersion();
  const first = monthStart(ym.year, ym.month);
  const last = monthEnd(ym.year, ym.month);
  const range = useRangeRecords(scope, first, last, version);
  // the latest watering of each plant however old (one small query, D70), not only what the month holds
  const lastWater = useLastWaterings(version);
  const timeline = useTimeline(scope, addDays(today, 1), version);

  const plantOf = useMemo(() => new Map(plants.map((p) => [p.plant_id, p])), [plants]);
  const active = plants.filter((p) => p.status === "active");
  const loaded = range.records ?? [];
  const monthRecords = filterRecords(loaded.filter((r) => r.date >= first && r.date <= last), filter);
  const dayRecords = sortDay(filterRecords(loaded.filter((r) => r.date === selected), filter));
  const listRecords = filterRecords(timeline.items, filter);
  const photoUrls = usePhotoUrls(view === "calendar" ? dayRecords : listRecords);

  // Due dates are computed here, not stored (D49). They follow the plant and kind filters.
  const waterInfo = useMemo(() => {
    if (!lastWater || (filter.marks.length > 0 && !filter.marks.includes("water"))) return { due: {}, overdue: [], never: [] };
    const shown = active.filter(
      (p) => (filter.plantIds.length === 0 || filter.plantIds.includes(p.plant_id)) && (filter.greenhouseIds.length === 0 || filter.greenhouseIds.includes(p.greenhouse_id)),
    );
    const recs = shown.map((p) => {
      const last = lastWater[p.plant_id] ?? null;
      return { p, last, rec: dueFor({ crop: usesAlocasiaProfile(p.crop) ? "alocasia" : "none", ...care[p.plant_id], water_log: waterLog(loaded, p.plant_id), last_watered: last }, today, CROP_IDS) };
    });
    return {
      due: upcoming(recs.map((r) => r.rec.next_water), first.slice(0, 7), today),
      overdue: recs.filter((r) => r.rec.overdue && r.last).map((r) => `${r.p.name} (마지막 물주기 ${daysBetween(r.last!, today)}일 전 기준)`),
      never: recs.filter((r) => !r.last).map((r) => r.p.name),
    };
    // `loaded` changes identity on every reload, which is exactly when the due dates can change
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [range.records, lastWater, plants, care, filter, first, today]);
  const due = waterInfo.due;

  function chooseView(v: View) {
    setView(v);
    try {
      window.localStorage.setItem(VIEW_KEY, v);
    } catch {
      // not remembered, nothing else changes
    }
  }

  function goMonth(by: number) {
    const to = shiftMonth(ym.year, ym.month, by);
    setYm(to);
    // keep a day of the shown month selected: today if it is in it, else the first day
    const start = monthStart(to.year, to.month);
    setSelected(today >= start && today <= monthEnd(to.year, to.month) ? today : start);
  }

  const toggle = (key: "plantIds" | "marks" | "greenhouseIds", id: string) =>
    setFilter((f) => {
      const list = f[key] as string[];
      return { ...f, [key]: list.includes(id) ? list.filter((x) => x !== id) : [...list, id] };
    });
  const filtered = filter.plantIds.length + filter.marks.length + filter.greenhouseIds.length > 0;
  const addStart = {
    greenhouseId: greenhouseId ?? filter.greenhouseIds[0] ?? greenhouses[0].id,
    date: view === "calendar" ? selected : today,
    plantIds: filter.plantIds.length === 1 ? filter.plantIds : [],
  };
  const openAdd = () => setSheet((s) => ({ open: true, n: s.n + 1 }));
  const openEdit = (record: RecordItem) => setSheet((s) => ({ open: true, n: s.n + 1, record }));
  const nothingYet = timeline.loaded && !timeline.error && timeline.items.length === 0 && loaded.length === 0;

  const row = (r: RecordItem) => (
    <RecordRow
      key={r.id}
      r={r}
      plantOf={plantOf}
      greenhouseName={greenhouseId ? undefined : greenhouses.find((g) => g.id === r.greenhouse_id)?.name}
      photoUrl={r.photo ? photoUrls[r.photo] : undefined}
      onOpen={() => openEdit(r)}
    />
  );

  return (
    <div className="space-y-3 pb-24">
      <div className="space-y-2">
        <div className="flex items-start gap-2">
          <div role="group" aria-label="거르기" className="flex flex-1 flex-wrap gap-2">
          <button type="button" aria-pressed={!filtered} className={chip} onClick={() => (setFilter(NO_FILTER), setPanel(null))}>
            전체
          </button>
          {!greenhouseId && greenhouses.length > 1 && (
            <button type="button" aria-expanded={panel === "greenhouse"} className={chip} onClick={() => setPanel(panel === "greenhouse" ? null : "greenhouse")}>
              온실{filter.greenhouseIds.length ? ` ${filter.greenhouseIds.length}` : ""}
            </button>
          )}
          <button type="button" aria-expanded={panel === "plant"} className={chip} onClick={() => setPanel(panel === "plant" ? null : "plant")}>
            식물{filter.plantIds.length ? ` ${filter.plantIds.length}` : ""}
          </button>
          <button type="button" aria-expanded={panel === "kind"} className={chip} onClick={() => setPanel(panel === "kind" ? null : "kind")}>
            종류{filter.marks.length ? ` ${filter.marks.length}` : ""}
          </button>
          </div>
          <div role="group" aria-label="보기" className="grid w-36 shrink-0 grid-cols-2 rounded-lg border bg-card p-1">
            {(["calendar", "list"] as const).map((v) => (
              <button
                key={v}
                type="button"
                aria-pressed={view === v}
                className="min-h-11 rounded-md text-sm font-medium text-muted-foreground transition-colors aria-pressed:bg-accent aria-pressed:text-accent-foreground"
                onClick={() => chooseView(v)}
              >
                {v === "calendar" ? "달력" : "목록"}
              </button>
            ))}
          </div>
        </div>
        {panel && (
          <div role="group" aria-label={panel === "plant" ? "식물 고르기" : panel === "kind" ? "종류 고르기" : "온실 고르기"} className="flex flex-wrap gap-2 rounded-xl border bg-card p-2">
            {panel === "plant" &&
              (plants.length === 0 ? (
                <p className="p-1 text-sm text-muted-foreground">식물이 아직 없어요.</p>
              ) : (
                plants.map((p) => (
                  <button key={p.plant_id} type="button" aria-pressed={filter.plantIds.includes(p.plant_id)} className={chip} onClick={() => toggle("plantIds", p.plant_id)}>
                    {p.name}
                    {p.status === "archived" ? " (보관)" : ""}
                  </button>
                ))
              ))}
            {panel === "kind" &&
              MARKS.map((m) => (
                <button key={m.id} type="button" aria-pressed={filter.marks.includes(m.id)} className={chip} onClick={() => toggle("marks", m.id)}>
                  <m.icon aria-hidden className="size-4" />
                  {m.label}
                </button>
              ))}
            {panel === "greenhouse" &&
              greenhouses.map((g) => (
                <button key={g.id} type="button" aria-pressed={filter.greenhouseIds.includes(g.id)} className={chip} onClick={() => toggle("greenhouseIds", g.id)}>
                  {g.name}
                </button>
              ))}
          </div>
        )}
        {filtered && (
          <ul aria-label="켜진 거르기" className="flex flex-wrap gap-2">
            {[
              ...filter.greenhouseIds.map((id) => ["greenhouseIds", id, greenhouses.find((g) => g.id === id)?.name ?? "온실"] as const),
              ...filter.plantIds.map((id) => ["plantIds", id, plantOf.get(id)?.name ?? "식물"] as const),
              ...filter.marks.map((id) => ["marks", id, MARKS.find((m) => m.id === id)!.label] as const),
            ].map(([key, id, label]) => (
              <li key={`${key}-${id}`}>
                <button type="button" aria-label={`${label} 거르기 끄기`} className="inline-flex min-h-11 items-center gap-1 rounded-lg bg-accent px-3 text-sm font-medium text-accent-foreground" onClick={() => toggle(key, id)}>
                  {label}
                  <XIcon aria-hidden className="size-4" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {range.error && <p role="alert" className="rounded-xl bg-warn-soft px-3 py-2 text-warn">기록을 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.</p>}
      {nothingYet && <p className="rounded-xl bg-info-soft px-3 py-2 text-info">아직 기록이 없어요. 물 준 날이나 사진 한 장으로 첫 기록을 남겨 보세요.</p>}

      {view === "calendar" ? (
        <>
          <CalendarGrid
            year={ym.year}
            month={ym.month}
            today={today}
            selected={selected}
            days={dayMarks(monthRecords)}
            due={due}
            onSelect={setSelected}
            onMonth={goMonth}
            onToday={() => (setYm(monthOf(today)), setSelected(today))}
          />
          {(waterInfo.overdue.length > 0 || waterInfo.never.length > 0) && (
            <div className="space-y-1 rounded-xl bg-info-soft px-3 py-2 text-sm text-info">
              {waterInfo.overdue.length > 0 && <p>물 줄 날이 지났어요 ({PROVISIONAL_LABEL}): {waterInfo.overdue.join(", ")}</p>}
              {waterInfo.never.length > 0 && <p>물주기 기록이 없어 예정일을 낼 수 없어요: {waterInfo.never.join(", ")}</p>}
            </div>
          )}
          {greenhouseId && active.length > 0 && (
            <Button variant="outline" size="lg" className="h-12 w-full gap-2 text-base" onClick={() => setWater((w) => ({ open: true, n: w.n + 1 }))}>
              <DropletIcon aria-hidden className="size-5" />
              오늘 물 줬어요
            </Button>
          )}
          <section aria-label={`${dateLabel(selected)} 기록`} className="rounded-2xl border bg-card px-3">
            <h2 className="pt-3 text-base font-bold">
              {dateLabel(selected)}
              {selected === today ? " · 오늘" : ""}
              {due[selected] ? <span className="ml-2 text-sm font-normal text-info">물 줄 예정 {due[selected]}개 (잠정 프로필)</span> : null}
            </h2>
            {dayRecords.length === 0 ? (
              <div className="space-y-2 py-3">
                <p className="text-muted-foreground">{selected > today ? "앞으로 올 날이에요. 기록은 그날 남길 수 있어요." : "이 날은 기록이 없어요"}</p>
                {selected <= today && (
                  <Button variant="outline" className="h-11 gap-1" onClick={openAdd}>
                    <PlusIcon aria-hidden className="size-4" />
                    기록
                  </Button>
                )}
              </div>
            ) : (
              <ul>{dayRecords.map(row)}</ul>
            )}
          </section>
        </>
      ) : (
        <TimelineList groups={groupTimeline(listRecords)} today={today} timeline={timeline} row={row} filtered={filtered} />
      )}

      <Link href="/records/trash" className="flex min-h-11 items-center justify-center text-sm text-muted-foreground underline">
        휴지통 · 지운 기록 되살리기
      </Link>

      <button
        type="button"
        className="fixed right-[max(1rem,calc(50vw-14rem+1rem))] bottom-[max(1rem,env(safe-area-inset-bottom))] z-30 inline-flex h-14 items-center gap-1 rounded-full bg-primary px-5 text-base font-bold text-primary-foreground shadow-lg outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        onClick={openAdd}
      >
        <PlusIcon aria-hidden className="size-5" />
        기록
      </button>

      {sheet.n > 0 && (
        <RecordSheet
          key={sheet.n}
          open={sheet.open}
          onOpenChange={(open) => setSheet((s) => ({ ...s, open }))}
          greenhouses={greenhouses}
          plants={plants}
          today={today}
          start={addStart}
          record={sheet.record}
          photoUrl={sheet.record?.photo ? photoUrls[sheet.record.photo] : undefined}
        />
      )}
      {greenhouseId && water.n > 0 && (
        <WaterTodaySheet key={water.n} open={water.open} onOpenChange={(open) => setWater((w) => ({ ...w, open }))} greenhouseId={greenhouseId} plants={active} today={today} />
      )}
    </div>
  );
}

function TimelineList({
  groups,
  today,
  timeline,
  row,
  filtered,
}: {
  groups: { date: string; items: RecordItem[] }[];
  today: string;
  timeline: ReturnType<typeof useTimeline>;
  row: (r: RecordItem) => React.ReactNode;
  filtered: boolean;
}) {
  const end = useRef<HTMLDivElement>(null);
  const { more, nextBefore, loading } = timeline;
  // Load the next page when the end of the list comes into view.
  useEffect(() => {
    const el = end.current;
    if (!el || !nextBefore) return;
    const seen = new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && more());
    seen.observe(el);
    return () => seen.disconnect();
  }, [more, nextBefore]);

  return (
    <div className="space-y-3">
      {timeline.error && <p role="alert" className="rounded-xl bg-warn-soft px-3 py-2 text-warn">목록을 불러오지 못했어요.</p>}
      {groups.map((g) => (
        <section key={g.date} aria-label={`${dateLabel(g.date)} 기록`} className="rounded-2xl border bg-card px-3">
          <h2 className="pt-3 text-base font-bold">
            {g.date.slice(0, 4) !== today.slice(0, 4) ? `${g.date.slice(0, 4)}년 ` : ""}
            {dateLabel(g.date)}
            {g.date === today ? " · 오늘" : ""}
          </h2>
          <ul>{g.items.map(row)}</ul>
        </section>
      ))}
      {timeline.loaded && groups.length === 0 && !nextBefore && filtered && <p className="rounded-2xl border bg-card p-6 text-center text-muted-foreground">거르기에 맞는 기록이 없어요.</p>}
      <div ref={end} />
      {nextBefore && (
        <Button variant="outline" className="h-11 w-full" disabled={loading} onClick={more}>
          {loading ? "불러오는 중…" : "이전 기록 더 보기"}
        </Button>
      )}
    </div>
  );
}

/** One measurement: size badge, cm and leaf count, leaf colour (as the homefarm.C plant card shows them). */
export function MeasureLine({ m }: { m: MeasureView }) {
  return (
    <span className="mt-0.5 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-sm text-muted-foreground">
      <span className={cn("rounded-full px-2 py-0.5 text-[13px] font-semibold", m.found ? "bg-info-soft text-info" : "bg-warn-soft text-warn")}>{m.size}</span>
      <span className="break-words">{m.text}</span>
      {m.colour && (
        <span className="inline-flex items-center gap-1">
          · 잎 색
          <span aria-hidden className="inline-block size-3 rounded-[3px] border" style={{ background: `rgb(${m.colour.join(",")})` }} />
          <span className="sr-only">RGB {m.colour.join(", ")}</span>
        </span>
      )}
      {m.stage && <span>· {m.stage}</span>}
    </span>
  );
}

function RecordRow({
  r,
  plantOf,
  greenhouseName,
  photoUrl,
  onOpen,
}: {
  r: RecordItem;
  plantOf: Map<string, Plant>;
  greenhouseName?: string;
  photoUrl?: string;
  onOpen: () => void;
}) {
  const Icon = ICON[MARK_OF[r.kind]];
  const who = r.kind === "scan" ? "" : r.plant_ids.length ? r.plant_ids.map((id) => plantOf.get(id)?.name ?? "지운 식물").join(", ") : "온실 전체";
  const text = r.kind === "scan" ? r.memo.replace(/^스캔: /, "") : recordText(r);
  const body = (
    <>
      <span className="inline-flex w-22 shrink-0 items-center gap-1 rounded-full bg-muted px-2 py-0.5 text-[13px] font-semibold">
        <Icon aria-hidden className="size-3.5" />
        {KIND_LABEL[r.kind]}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block font-semibold">
          {[greenhouseName, who].filter(Boolean).join(" · ") || "온실 전체"}
          {r.time && <span className="ml-1.5 text-sm font-normal text-muted-foreground">{r.time}</span>}
        </span>
        {r.measure ? <MeasureLine m={r.measure} /> : text && <span className="block text-sm break-words text-muted-foreground">{text}</span>}
        {r.readonly && (
          <span className="block text-[13px] text-muted-foreground">
            {r.href ? "자동으로 남은 기록 · 눌러서 스캔 보기" : r.measure ? "사진에서 잰 제안 값 · 자동으로 남은 기록" : "자동으로 남은 기록"}
          </span>
        )}
      </span>
      {r.kind === "photo" &&
        (photoUrl ? (
          <Image src={photoUrl} alt="" width={56} height={56} unoptimized className="size-14 shrink-0 rounded-lg object-cover" />
        ) : (
          <span aria-hidden className="size-14 shrink-0 rounded-lg bg-muted" />
        ))}
    </>
  );
  const rowClass = "flex min-h-14 w-full items-start gap-2 py-3 text-left";
  return (
    <li className="border-b last:border-b-0">
      {r.readonly ? (
        r.href ? (
          <Link href={r.href} className={rowClass}>
            {body}
          </Link>
        ) : (
          <div className={rowClass}>{body}</div>
        )
      ) : (
        <button type="button" aria-label={`${KIND_LABEL[r.kind]} 기록 고치기: ${who}`} className={cn(rowClass, "rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring/50")} onClick={onOpen}>
          {body}
        </button>
      )}
    </li>
  );
}
