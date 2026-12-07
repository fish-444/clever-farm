// The record rules on a plain list (the demo data, and the reference for what the database version must do).
import { checkInput } from "./calendar";
import type { RecordInput, RecordItem } from "./types";

export class RecordError extends Error {
  /** `message` is the Korean line shown to the owner. */
  constructor(message: string) {
    super(message);
  }
}

/** Adds a record, or replaces `existing` (same id). Returns the new list; the input list is not changed. */
export function saveRecord(
  list: RecordItem[],
  input: RecordInput,
  existing: RecordItem | undefined,
  today: string,
  now: string,
  newId: () => string,
  photo: string | null,
): RecordItem[] {
  if (existing?.readonly) throw new RecordError("자동으로 생긴 기록은 여기서 고칠 수 없어요");
  if (existing && existing.kind !== input.kind) throw new RecordError("기록 종류는 바꿀 수 없어요");
  const problem = checkInput(input, today, !existing);
  if (problem) throw new RecordError(problem);
  const item: RecordItem = {
    id: existing?.id ?? newId(),
    kind: input.kind,
    greenhouse_id: input.greenhouse_id,
    plant_ids: [...new Set(input.plant_ids)],
    date: input.date,
    time: input.time,
    memo: input.memo.trim(),
    amount: input.kind === "fertilizer" ? input.amount : null,
    unit: input.kind === "fertilizer" && input.amount !== null ? input.unit?.trim() || null : null,
    photo: existing ? existing.photo : photo,
    created_at: existing?.created_at ?? now,
    readonly: false,
  };
  let rest = list.filter((r) => r.id !== item.id);
  if (item.kind === "water") {
    // One watering per plant per day (the database has the same rule): the newer record takes the plant over.
    rest = rest
      .map((r) =>
        r.kind === "water" && r.date === item.date ? { ...r, plant_ids: r.plant_ids.filter((p) => !item.plant_ids.includes(p)) } : r,
      )
      .filter((r) => r.kind !== "water" || r.plant_ids.length > 0);
  }
  return [...rest, item];
}

/** Delete = into the trash (D70): the record is only marked, so it can come back. */
export function removeRecord(list: RecordItem[], record: RecordItem, now: string): RecordItem[] {
  if (record.readonly) throw new RecordError("자동으로 생긴 기록은 여기서 지울 수 없어요");
  return list.map((r) => (r.id === record.id ? { ...r, deleted_at: now } : r));
}

export function restoreRecord(list: RecordItem[], id: string): RecordItem[] {
  return list.map((r) => (r.id === id ? { ...r, deleted_at: null } : r));
}

/** Final delete from the trash. Only trashed records can go. */
export function purgeRecord(list: RecordItem[], id: string): RecordItem[] {
  return list.filter((r) => r.id !== id || !r.deleted_at);
}

/** plant id -> its latest watering day, however old. Trashed records do not count. */
export function latestWaterings(records: RecordItem[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const r of records)
    if (r.kind === "water" && !r.deleted_at) for (const p of r.plant_ids) if (!out[p] || r.date > out[p]) out[p] = r.date;
  return out;
}

/** Watering days of one plant, oldest first. */
export function waterLog(records: RecordItem[], plantId: string): string[] {
  return records
    .filter((r) => r.kind === "water" && !r.deleted_at && r.plant_ids.includes(plantId))
    .map((r) => r.date)
    .sort();
}
