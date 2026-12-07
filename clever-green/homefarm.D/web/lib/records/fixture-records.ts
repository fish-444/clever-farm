// RecordsRepository on fake data: a list in memory, kept in localStorage so a reload keeps the demo.
import { addDays, localDate } from "./dates";
import { latestWaterings, purgeRecord, RecordError, removeRecord, restoreRecord, saveRecord } from "./memory";
import { scanRow } from "./calendar";
import type { RecordsRepository } from "./repository";
import type { PlantCare, RecordInput, RecordItem, Scope, TrashEntry } from "./types";

const KEY = "clever-green-demo-records-v1";
/** Demo photos are kept small: they live in localStorage. */
const DEMO_PHOTO_SIDE = 480;

type ScanLike = Parameters<typeof scanRow>[0];

/** A few records around today for the fixture's 예시 온실 A, so the calendar is not empty. */
export function demoSeed(today: string): RecordItem[] {
  const base = { greenhouse_id: "gh-a", time: null, amount: null, unit: null, photo: null, readonly: false };
  const on = (n: number) => addDays(today, -n);
  return [
    { ...base, id: "demo-r1", kind: "repot", plant_ids: ["p2"], date: on(20), memo: "한 치수 큰 화분으로", created_at: `${on(20)}T09:00:00.000Z` },
    { ...base, id: "demo-r2", kind: "water", plant_ids: ["p1", "p2"], date: on(12), memo: "", created_at: `${on(12)}T09:00:00.000Z` },
    { ...base, id: "demo-r3", kind: "fertilizer", plant_ids: ["p1"], date: on(9), time: "08:30", memo: "액체 비료", amount: 5, unit: "ml", created_at: `${on(9)}T09:00:00.000Z` },
    { ...base, id: "demo-r4", kind: "water", plant_ids: ["p1", "p2"], date: on(4), time: "19:00", memo: "", created_at: `${on(4)}T09:00:00.000Z` },
    { ...base, id: "demo-r5", kind: "comment", plant_ids: [], date: on(2), memo: "조명 시간을 한 시간 늘렸어요", created_at: `${on(2)}T09:00:00.000Z` },
  ];
}

async function toDataUrl(file: Blob): Promise<string> {
  const { preparePhoto } = await import("@/lib/scan/prepare-photo");
  const { blob } = await preparePhoto(file, DEMO_PHOTO_SIDE);
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = () => reject(new Error("photo could not be read"));
    reader.readAsDataURL(blob);
  });
}

export class FixtureRecords implements RecordsRepository {
  readonly mode = "fixture" as const;
  private list: RecordItem[] | null = null;
  private listeners = new Set<() => void>();
  private n = 0;

  constructor(
    private storage: Storage | null,
    private scans: () => Promise<ScanLike[]>,
    private clock: () => Date = () => new Date(),
    private photoOf: (file: Blob) => Promise<string> = toDataUrl,
  ) {}

  private own(): RecordItem[] {
    if (this.list) return this.list;
    try {
      const t = this.storage?.getItem(KEY);
      if (t) return (this.list = JSON.parse(t) as RecordItem[]);
    } catch {
      // unreadable storage: start from the seed
    }
    return (this.list = demoSeed(localDate(this.clock())));
  }

  private keep(list: RecordItem[]) {
    this.list = list;
    try {
      this.storage?.setItem(KEY, JSON.stringify(list));
    } catch {
      // storage full or blocked: the demo keeps working in memory
    }
    this.changed();
  }

  changed() {
    this.listeners.forEach((l) => l());
  }

  private async all(scope: Scope): Promise<RecordItem[]> {
    const rows = [...this.own().filter((r) => !r.deleted_at), ...(await this.scans()).map(scanRow)];
    return scope.greenhouseId ? rows.filter((r) => r.greenhouse_id === scope.greenhouseId) : rows;
  }

  async listRange(scope: Scope, from: string, to: string) {
    return (await this.all(scope)).filter((r) => r.date >= from && r.date <= to);
  }

  async listPage(scope: Scope, before: string, limit: number) {
    const older = (await this.all(scope)).filter((r) => r.date < before).sort((a, b) => b.date.localeCompare(a.date));
    if (older.length <= limit) return { items: older, nextBefore: null };
    const lastDay = older[limit - 1].date; // finish the day the limit falls in
    const items = older.filter((r) => r.date >= lastDay);
    return { items, nextBefore: items.length < older.length ? lastDay : null };
  }

  async plantCare(): Promise<Record<string, PlantCare>> {
    return {};
  }

  async save(input: RecordInput, existing?: RecordItem) {
    const now = this.clock();
    let photo: string | null = null;
    if (!existing && input.kind === "photo" && input.file) {
      try {
        photo = await this.photoOf(input.file);
      } catch {
        throw new RecordError("사진을 읽지 못했어요. 다른 사진으로 해 보세요");
      }
    }
    const id = () => `demo-${now.getTime()}-${++this.n}`;
    const time = input.time ?? null;
    this.keep(saveRecord(this.own(), { ...input, time }, existing, localDate(now), now.toISOString(), id, photo));
  }

  async remove(record: RecordItem) {
    this.keep(removeRecord(this.own(), record, this.clock().toISOString()));
  }

  async lastWaterings() {
    return latestWaterings(this.own());
  }

  // shortcut: the demo has records in the trash only; a demo plant taken back by a scan is removed by logic.ts
  // (no plant trash), upgrade if the demo must show it.
  async listTrash(): Promise<TrashEntry[]> {
    return this.own()
      .filter((r) => r.deleted_at)
      .sort((a, b) => b.deleted_at!.localeCompare(a.deleted_at!))
      .map((record) => ({ kind: "record", record, deleted_at: record.deleted_at! }));
  }

  async restore(entry: TrashEntry) {
    if (entry.kind === "record") this.keep(restoreRecord(this.own(), entry.record.id));
    return null;
  }

  async purge(entry: TrashEntry) {
    if (entry.kind === "record") this.keep(purgeRecord(this.own(), entry.record.id));
  }

  async photoUrls(photos: string[]) {
    return Object.fromEntries(photos.map((p) => [p, p]));
  }

  subscribe(listener: () => void) {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  async reset() {
    this.list = null;
    try {
      this.storage?.removeItem(KEY);
    } catch {
      // nothing stored
    }
    this.changed();
  }
}
