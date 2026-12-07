// Pure rules of the 기록 tab: month grid, day marks, filters, order, checks before saving. No React, no network.
import { addDays, dateLabel, isDate, localDate, monthEnd, monthStart, weekday } from "./dates";
import { KIND_LABEL, MARK_OF, MARKS, MEMO_MAX, type Mark, type RecordInput, type RecordItem } from "./types";

/** Weeks of a month, Sunday first. Days outside the month are null. */
export function monthGrid(year: number, month: number): (string | null)[][] {
  const first = monthStart(year, month);
  const last = monthEnd(year, month);
  const cells: (string | null)[] = Array(weekday(first)).fill(null);
  for (let d = first; d <= last; d = addDays(d, 1)) cells.push(d);
  while (cells.length % 7) cells.push(null);
  const weeks: (string | null)[][] = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

export interface DayMarks {
  /** Marks present that day, in the fixed order of MARKS. */
  marks: Mark[];
  /** Number of records per mark. */
  counts: Partial<Record<Mark, number>>;
}

export function dayMarks(records: RecordItem[]): Map<string, DayMarks> {
  const days = new Map<string, DayMarks>();
  for (const r of records) {
    const day = days.get(r.date) ?? { marks: [], counts: {} };
    const m = MARK_OF[r.kind];
    day.counts[m] = (day.counts[m] ?? 0) + 1;
    days.set(r.date, day);
  }
  for (const day of days.values()) day.marks = MARKS.map((m) => m.id).filter((m) => day.counts[m]);
  return days;
}

/** The marks that fit a day cell and how many are left over ("+n"). */
export function fitMarks<T>(marks: T[], max: number): { shown: T[]; more: number } {
  if (marks.length <= max) return { shown: marks, more: 0 };
  return { shown: marks.slice(0, max - 1), more: marks.length - (max - 1) };
}

/** What a screen reader says for a day: the date and what it holds. */
export function daySpokenLabel(date: string, today: string, day: DayMarks | undefined, dueCount: number): string {
  const parts = [dateLabel(date)];
  if (date === today) parts.push("오늘");
  for (const m of MARKS) {
    const n = day?.counts[m.id];
    if (n) parts.push(`${m.label} ${n}`);
  }
  if (dueCount) parts.push(`물 줄 예정 ${dueCount}`);
  if (parts.length === (date === today ? 2 : 1)) parts.push("기록 없음");
  return parts.join(", ");
}

export interface Filter {
  /** Empty = every plant. A record matches when it names at least one of them. */
  plantIds: string[];
  /** Empty = every kind. */
  marks: Mark[];
  /** Empty = every greenhouse (only the all-greenhouse view sets this). */
  greenhouseIds: string[];
}

export const NO_FILTER: Filter = { plantIds: [], marks: [], greenhouseIds: [] };

export function filterRecords(records: RecordItem[], f: Filter): RecordItem[] {
  return records.filter(
    (r) =>
      (f.greenhouseIds.length === 0 || f.greenhouseIds.includes(r.greenhouse_id)) &&
      (f.marks.length === 0 || f.marks.includes(MARK_OF[r.kind])) &&
      (f.plantIds.length === 0 || r.plant_ids.some((id) => f.plantIds.includes(id))),
  );
}

/** Day list: by time of day, records without a time after those with one, then in the order written. */
export function sortDay(records: RecordItem[]): RecordItem[] {
  return [...records].sort(
    (a, b) => (a.time ?? "99:99").localeCompare(b.time ?? "99:99") || a.created_at.localeCompare(b.created_at),
  );
}

/** Timeline: newest day first; inside a day the latest record first. */
export function groupTimeline(records: RecordItem[]): { date: string; items: RecordItem[] }[] {
  const days = new Map<string, RecordItem[]>();
  for (const r of records) days.set(r.date, [...(days.get(r.date) ?? []), r]);
  return [...days.keys()]
    .sort((a, b) => b.localeCompare(a))
    .map((date) => ({ date, items: sortDay(days.get(date)!).reverse() }));
}

/** Arrow keys on the calendar: the day the focus moves to, or null for other keys. */
export function moveDay(date: string, key: string): string | null {
  const step: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
  return key in step ? addDays(date, step[key]) : null;
}

/** Why this input cannot be saved, in the words shown to the owner; null when it can. */
export function checkInput(input: RecordInput, today: string, isNew: boolean): string | null {
  if (!isDate(input.date)) return "날짜를 골라 주세요";
  if (input.date > today) return "앞으로 올 날짜에는 기록할 수 없어요";
  if (input.time !== null && !/^([01]\d|2[0-3]):[0-5]\d$/.test(input.time)) return "시각을 다시 확인해 주세요";
  if (input.memo.length > MEMO_MAX) return `메모는 ${MEMO_MAX}자까지 쓸 수 있어요`;
  if (input.kind === "water" && input.plant_ids.length === 0) return "물 준 식물을 골라 주세요";
  if (input.kind === "comment" && input.memo.trim() === "") return "코멘트 내용을 써 주세요";
  if (input.kind === "photo" && input.plant_ids.length > 1) return "사진은 식물 하나 또는 온실 전체에 남겨요";
  if (input.kind === "photo" && isNew && !input.file) return "사진을 골라 주세요";
  if (input.amount !== null && !(input.amount > 0)) return "양은 0보다 큰 숫자로 써 주세요";
  return null;
}

/** One line of content for a row: amount, memo. */
export function recordText(r: RecordItem): string {
  const amount = r.amount !== null ? `${r.amount}${r.unit ? ` ${r.unit}` : ""}` : "";
  return [amount, r.memo].filter(Boolean).join(" · ");
}

/** "스캔: 자동 등록 7 · 확인 필요 2" from the per-item marks of a shelf scan. */
export function scanSummary(items: { mark: string }[], undone: boolean): string {
  const n = (m: string) => items.filter((x) => x.mark === m).length;
  const parts = [`자동 등록 ${n("auto")}`, `확인 필요 ${n("needs_check")}`];
  const owner = n("confirmed") + n("edited");
  if (owner) parts.push(`확인함 ${owner}`);
  return `${KIND_LABEL.scan}: ${parts.join(" · ")}${undone ? " (되돌린 스캔)" : ""}`;
}

/**
 * One timeline page out of several sources, each read newest first with the same row limit. A source that
 * returned a full page may hold more rows on or before its last day, so only days after the latest such day
 * are complete. Returns those days and where the next page starts (exclusive); null when nothing is left.
 */
export function mergePage(sources: { items: RecordItem[]; full: boolean }[]): { items: RecordItem[]; nextBefore: string | null } {
  const all = sources.flatMap((s) => s.items);
  const cut = sources
    .filter((s) => s.full && s.items.length > 0)
    .map((s) => s.items.reduce((min, r) => (r.date < min ? r.date : min), s.items[0].date))
    .sort()
    .pop();
  if (cut === undefined) return { items: all, nextBefore: null };
  return { items: all.filter((r) => r.date > cut), nextBefore: addDays(cut, 1) };
}

export function clockTime(d: Date): string {
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** The read-only row a shelf scan leaves on the day it happened. */
export function scanRow(s: { scan_id: string; greenhouse_id: string; applied_at: string; items: { mark: string }[]; undone_at: string | null }): RecordItem {
  const at = new Date(s.applied_at);
  return {
    id: `scan-${s.scan_id}`,
    kind: "scan",
    greenhouse_id: s.greenhouse_id,
    plant_ids: [],
    date: localDate(at),
    time: clockTime(at),
    memo: scanSummary(s.items, s.undone_at !== null),
    amount: null,
    unit: null,
    photo: null,
    created_at: s.applied_at,
    readonly: true,
    href: `/greenhouses/${s.greenhouse_id}/scan/${s.scan_id}`,
  };
}
