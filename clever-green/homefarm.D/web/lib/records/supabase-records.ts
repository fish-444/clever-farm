// RecordsRepository on Supabase. Runs in the browser with the signed-in user's session; Row Level Security limits
// every read and write to the owner's rows. Every write goes straight to Supabase (no analysis server needed).
//
// Record kind -> table:
//   물주기 water_logs · 비료 / 분갈이 / 기타 관리 care_logs · 코멘트 day_comments · 사진 photos (kind 'plant')
//   automatic rows (read-only): scans (kind 'shelf'), observations
// A record that covers several plants is one row per plant with the same group_id (decision D66).
// Delete = deleted_at mark (the trash, D70); every normal read skips marked rows. A plant a scan made and that was
// taken back is marked too (by save_shelf_state), together with the owner's records of it.
import type { SupabaseClient } from "@supabase/supabase-js";
import { createClient } from "@/lib/supabase/client";
import { preparePhoto } from "@/lib/scan/prepare-photo";
import { checkInput, mergePage, scanRow } from "./calendar";
import { addDays, localDate } from "./dates";
import { measurePlantPhoto, measureView, type PlantMeasure } from "./measure";
import { RecordError } from "./memory";
import type { RecordsRepository } from "./repository";
import type { PlantCare, RecordInput, RecordItem, RecordKind, Scope, TrashEntry } from "./types";

import { PHOTO_BUCKET as BUCKET } from "../account/storage-list";
const SIGNED_URL_SECONDS = 3600;
/** How long the plant list (id -> greenhouse, soil, interval) is reused between reads. */
const PLANTS_REUSE_MS = 5000;
const CARE_TYPE: Partial<Record<RecordKind, string>> = { fertilizer: "비료", repot: "화분갈이", care: "기타" };

type Row = Record<string, unknown>;
type Window = { from: string; to: string } | { before: string; limit: number };
const ALL_DAYS: Window = { from: "0001-01-01", to: "9999-12-31" };

interface Chain<T> {
  is(column: string, value: null): T;
  not(column: string, operator: string, value: null): T;
  gte(column: string, value: string): T;
  lte(column: string, value: string): T;
  lt(column: string, value: string): T;
  order(column: string, options: { ascending: boolean }): T;
  limit(count: number): T;
}

/** A date range, or one page of the newest rows before a day; normal rows, or only those in the trash. */
function within<T extends Chain<T>>(query: T, column: string, w: Window, trash = false): T {
  const q = trash ? query.not("deleted_at", "is", null) : query.is("deleted_at", null);
  return "from" in w
    ? q.gte(column, w.from).lte(column, w.to)
    : q.lt(column, w.before).order(column, { ascending: false }).limit(w.limit);
}

const localMidnight = (day: string) => new Date(`${day}T00:00:00`).toISOString();
const hhmm = (t: unknown) => (typeof t === "string" ? t.slice(0, 5) : null);

/** Rows of one table -> records: rows with the same group_id are one record. */
function group(rows: Row[], make: (first: Row) => Omit<RecordItem, "id" | "plant_ids" | "rows"> | null): RecordItem[] {
  const out = new Map<string, RecordItem>();
  for (const r of rows) {
    const id = (r.group_id as string | null) ?? (r.id as string);
    let item = out.get(id);
    if (!item) {
      const made = make(r);
      if (!made) continue;
      item = { ...made, id, plant_ids: [], rows: {} };
      out.set(id, item);
    }
    const plant = (r.plant_id as string | null) ?? "";
    if (plant) item.plant_ids.push(plant);
    item.rows![plant] = r.id as string;
  }
  return [...out.values()];
}

/** Rows of the four owner tables -> records (one list per table, in the order water, care, notes, photos). */
function ownerItems(t: { water: Row[]; care: Row[]; notes: Row[]; photos: Row[] }, greenhouseOf: Map<string, string>): { rows: Row[]; items: RecordItem[] }[] {
  const base = { amount: null, unit: null, photo: null, readonly: false };
  return [
    {
      rows: t.water,
      items: group(t.water, (r) => {
        const gh = greenhouseOf.get(r.plant_id as string);
        if (!gh) return null;
        return { ...base, kind: "water", greenhouse_id: gh, date: r.watered_on as string, time: hhmm(r.at_time), memo: (r.note as string | null) ?? "", created_at: r.created_at as string };
      }),
    },
    {
      rows: t.care,
      items: group(t.care, (r) => {
        const type = r.type as string;
        const kind: RecordKind = type === "비료" ? "fertilizer" : type === "화분갈이" ? "repot" : "care";
        // 지지대 / 가지치기 come from the old app: shown as 기타 관리 with the type in front of the text
        const text = [type !== "기타" && kind === "care" ? type : "", (r.text as string | null) ?? ""].filter(Boolean).join(" · ");
        return {
          ...base,
          kind,
          greenhouse_id: r.workbench_id as string,
          date: r.on_date as string,
          time: hhmm(r.at_time),
          memo: text,
          amount: r.amount === null ? null : Number(r.amount),
          unit: (r.unit as string | null) ?? null,
          created_at: r.created_at as string,
        };
      }),
    },
    {
      rows: t.notes,
      items: group(t.notes, (r) => ({
        ...base,
        kind: "comment",
        greenhouse_id: r.workbench_id as string,
        date: r.on_date as string,
        time: hhmm(r.at_time),
        memo: r.text as string,
        created_at: r.created_at as string,
      })),
    },
    {
      rows: t.photos,
      items: group(t.photos, (r) =>
        r.workbench_id
          ? {
              ...base,
              kind: "photo",
              greenhouse_id: r.workbench_id as string,
              date: r.taken_on as string,
              time: hhmm(r.at_time),
              memo: (r.note as string | null) ?? "",
              photo: r.storage_path as string,
              created_at: r.created_at as string,
            }
          : null,
      ),
    },
  ];
}

function tableOfItem(record: RecordItem): string {
  return record.kind === "photo" ? "photos" : tableOf(record.kind);
}

export class SupabaseRecords implements RecordsRepository {
  readonly mode = "backend" as const;
  private listeners = new Set<() => void>();
  private plantRows: { at: number; rows: Promise<Row[]> } | null = null;

  constructor(
    private supabase: SupabaseClient = createClient(),
    private clock: () => Date = () => new Date(),
    private measureUrl: string = process.env.NEXT_PUBLIC_MEASURE_URL ?? "",
    private fetchFn: typeof fetch = (...args) => fetch(...args),
  ) {}

  changed() {
    this.plantRows = null;
    this.listeners.forEach((l) => l());
  }

  subscribe(listener: () => void) {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private plants(): Promise<Row[]> {
    const now = Date.now();
    if (!this.plantRows || now - this.plantRows.at > PLANTS_REUSE_MS) {
      const rows = (async () => {
        const { data, error } = await this.supabase.from("plants").select("id,workbench_id,name,soil,water_interval_days,deleted_at");
        if (error) throw new Error("plants could not be read");
        return data as Row[];
      })();
      this.plantRows = { at: now, rows };
      rows.catch(() => (this.plantRows = null));
    }
    return this.plantRows.rows;
  }

  /** Plants not in the trash. */
  private async livePlants(): Promise<Row[]> {
    return (await this.plants()).filter((p) => !p.deleted_at);
  }

  async plantCare(): Promise<Record<string, PlantCare>> {
    return Object.fromEntries(
      (await this.livePlants()).map((p) => [
        p.id as string,
        { soil: (p.soil as string | null) ?? null, water_interval_days: p.water_interval_days === null ? null : Number(p.water_interval_days) },
      ]),
    );
  }

  /** One query per kind. `full` says whether a page query hit its row limit. */
  private async read(scope: Scope, w: Window): Promise<{ items: RecordItem[]; full: boolean }[]> {
    const plants = await this.livePlants();
    const greenhouseOf = new Map(plants.map((p) => [p.id as string, p.workbench_id as string]));
    const scopePlants = scope.greenhouseId ? plants.filter((p) => p.workbench_id === scope.greenhouseId).map((p) => p.id as string) : null;
    const limit = "limit" in w ? w.limit : Infinity;
    const db = this.supabase;

    let { water, care, notes, photos } = this.ownerQueries(w, false);
    // observations have no deleted_at: rows of a trashed plant drop out below (its greenhouse is unknown here)
    let seen = db.from("observations").select("id,plant_id,on_date,created_at,measured");
    seen = "from" in w ? seen.gte("on_date", w.from).lte("on_date", w.to) : seen.lt("on_date", w.before).order("on_date", { ascending: false }).limit(w.limit);
    // scans.at is a moment, not a date: compare with the device's local midnights
    let scans = db.from("scans").select("id,workbench_id,at,items_state,undone_at").eq("kind", "shelf");
    scans =
      "from" in w
        ? scans.gte("at", localMidnight(w.from)).lt("at", localMidnight(addDays(w.to, 1)))
        : scans.lt("at", localMidnight(w.before)).order("at", { ascending: false }).limit(w.limit);
    if (scope.greenhouseId) {
      // water_logs and observations have no workbench column: filter by the greenhouse's plants
      water = water.in("plant_id", scopePlants!);
      seen = seen.in("plant_id", scopePlants!);
      care = care.eq("workbench_id", scope.greenhouseId);
      notes = notes.eq("workbench_id", scope.greenhouseId);
      photos = photos.eq("workbench_id", scope.greenhouseId);
      scans = scans.eq("workbench_id", scope.greenhouseId);
    }
    const noPlants = scopePlants !== null && scopePlants.length === 0;
    const empty = { data: [] as Row[], error: null };
    const [wa, se, ca, no, ph, sc] = await Promise.all([noPlants ? empty : water, noPlants ? empty : seen, care, notes, photos, scans]);
    if (wa.error || se.error || ca.error || no.error || ph.error || sc.error) throw new Error("records could not be read");

    const own = ownerItems({ water: wa.data, care: ca.data, notes: no.data, photos: ph.data }, greenhouseOf);
    const base = { amount: null, unit: null, photo: null, readonly: false };
    const sources: { rows: Row[]; items: RecordItem[] }[] = [
      ...own,
      {
        rows: se.data,
        items: group(se.data, (r) => {
          const gh = greenhouseOf.get(r.plant_id as string);
          if (!gh) return null;
          const measure = measureView(r.measured as PlantMeasure["measured"] | null);
          return { ...base, kind: "analysis", greenhouse_id: gh, date: r.on_date as string, time: null, memo: measure.text, measure, created_at: r.created_at as string, readonly: true };
        }),
      },
      {
        rows: sc.data,
        items: (sc.data as Row[]).map((r) =>
          scanRow({
            scan_id: r.id as string,
            greenhouse_id: r.workbench_id as string,
            applied_at: new Date(r.at as string).toISOString(),
            items: (r.items_state as { mark: string }[] | null) ?? [],
            undone_at: (r.undone_at as string | null) ?? null,
          }),
        ),
      },
    ];
    return sources.map((s) => ({ items: s.items, full: s.rows.length >= limit }));
  }

  /** The four tables the owner writes, for a window; normal rows or trashed rows. */
  private ownerQueries(w: Window, trash: boolean) {
    const db = this.supabase;
    return {
      water: within(db.from("water_logs").select("id,plant_id,watered_on,group_id,note,at_time,created_at,deleted_at"), "watered_on", w, trash),
      care: within(db.from("care_logs").select("id,workbench_id,plant_id,on_date,type,text,amount,unit,group_id,at_time,created_at,deleted_at"), "on_date", w, trash),
      notes: within(db.from("day_comments").select("id,workbench_id,plant_id,on_date,text,group_id,at_time,created_at,deleted_at"), "on_date", w, trash),
      photos: within(
        db.from("photos").select("id,workbench_id,plant_id,taken_on,storage_path,note,at_time,created_at,deleted_at").eq("kind", "plant"),
        "taken_on",
        w,
        trash,
      ),
    };
  }

  async lastWaterings() {
    const { data, error } = await this.supabase.rpc("latest_waterings");
    if (error) throw new Error("latest waterings could not be read");
    return Object.fromEntries((data as { plant_id: string; last_on: string }[]).map((r) => [r.plant_id, r.last_on]));
  }

  async listTrash(): Promise<TrashEntry[]> {
    this.plantRows = null; // the trash must show what is there now
    const plants = await this.plants();
    const greenhouseOf = new Map(plants.map((p) => [p.id as string, p.workbench_id as string]));
    const gone = new Map(plants.filter((p) => p.deleted_at).map((p) => [p.id as string, p.deleted_at as string]));
    const q = this.ownerQueries(ALL_DAYS, true);
    const [wa, ca, no, ph] = await Promise.all([q.water, q.care, q.notes, q.photos]);
    if (wa.error || ca.error || no.error || ph.error) throw new Error("trash could not be read");

    // rows that went to the trash together with their plant are listed under that plant, not on their own
    const withPlant = new Map<string, number>();
    const alone = (rows: Row[]) =>
      rows.filter((r) => {
        const mark = gone.get(r.plant_id as string);
        if (mark === undefined || mark !== r.deleted_at) return true;
        withPlant.set(r.plant_id as string, (withPlant.get(r.plant_id as string) ?? 0) + 1);
        return false;
      });
    const deletedAt = new Map<string, string>();
    for (const r of [...wa.data, ...ca.data, ...no.data, ...ph.data] as Row[]) deletedAt.set((r.group_id as string | null) ?? (r.id as string), r.deleted_at as string);
    const records = ownerItems({ water: alone(wa.data), care: alone(ca.data), notes: alone(no.data), photos: alone(ph.data) }, greenhouseOf).flatMap((s) => s.items);

    const entries: TrashEntry[] = [
      ...records.map((record) => {
        const at = deletedAt.get(record.id) ?? "";
        return { kind: "record" as const, record: { ...record, deleted_at: at }, deleted_at: at };
      }),
      ...plants
        .filter((p) => p.deleted_at)
        .map((p) => ({
          kind: "plant" as const,
          id: p.id as string,
          name: (p.name as string | null) ?? "이름 없는 식물",
          greenhouse_id: (p.workbench_id as string | null) ?? null,
          deleted_at: p.deleted_at as string,
          records: withPlant.get(p.id as string) ?? 0,
        })),
    ];
    return entries.sort((a, b) => b.deleted_at.localeCompare(a.deleted_at));
  }

  async restore(entry: TrashEntry) {
    if (entry.kind === "plant") {
      const { data, error } = await this.supabase.rpc("restore_plant", { p_plant: entry.id });
      if (error) throw new Error("plant could not be restored");
      this.changed();
      return (data as { place_cleared?: boolean } | null)?.place_cleared ? "그 자리에 다른 식물이 있어서 자리 없이 돌려놨어요. 칸을 골라 주세요." : null;
    }
    const plants = await this.plants();
    if (entry.record.plant_ids.some((id) => plants.some((p) => p.id === id && p.deleted_at)))
      throw new RecordError("이 기록의 식물이 휴지통에 있어요. 식물을 먼저 복원해 주세요");
    const { error } = await this.supabase.from(tableOfItem(entry.record)).update({ deleted_at: null }).in("id", Object.values(entry.record.rows ?? {}));
    if (error) throw new Error("record could not be restored");
    this.changed();
    return null;
  }

  async purge(entry: TrashEntry) {
    const db = this.supabase;
    if (entry.kind === "plant") {
      // its trashed photos first (file, then row): deleting the plant alone would leave them without a plant
      const { data, error } = await db.from("photos").select("id,storage_path").eq("plant_id", entry.id).not("deleted_at", "is", null);
      if (error) throw new Error("plant photos could not be read");
      await this.purgePhotos(data as Row[]);
      const gone = await db.from("plants").delete().eq("id", entry.id).not("deleted_at", "is", null);
      if (gone.error) throw new Error("plant could not be deleted");
    } else if (entry.record.kind === "photo") {
      await this.purgePhotos([{ id: entry.record.id, storage_path: entry.record.photo }]);
    } else {
      const { error } = await db.from(tableOfItem(entry.record)).delete().in("id", Object.values(entry.record.rows ?? {})).not("deleted_at", "is", null);
      if (error) throw new Error("record could not be deleted");
    }
    this.changed();
  }

  /** The file first: if the row delete then fails, deleting again still works. */
  private async purgePhotos(rows: Row[]) {
    const paths = rows.map((r) => r.storage_path as string | null).filter((p): p is string => !!p);
    if (paths.length) {
      const gone = await this.supabase.storage.from(BUCKET).remove(paths);
      if (gone.error) throw new Error("photo file could not be removed");
    }
    if (rows.length) {
      const { error } = await this.supabase.from("photos").delete().in("id", rows.map((r) => r.id as string)).not("deleted_at", "is", null);
      if (error) throw new Error("photo record could not be removed");
    }
  }

  async listRange(scope: Scope, from: string, to: string) {
    return (await this.read(scope, { from, to })).flatMap((s) => s.items);
  }

  async listPage(scope: Scope, before: string, limit: number) {
    const page = mergePage(await this.read(scope, { before, limit }));
    if (page.items.length > 0 || page.nextBefore === null) return page;
    // More rows than the limit on one single day: read that whole day instead.
    const day = addDays(page.nextBefore, -1);
    return { items: await this.listRange(scope, day, day), nextBefore: day };
  }

  async save(input: RecordInput, existing?: RecordItem) {
    if (existing?.readonly) throw new RecordError("자동으로 생긴 기록은 여기서 고칠 수 없어요");
    if (existing && existing.kind !== input.kind) throw new RecordError("기록 종류는 바꿀 수 없어요");
    const problem = checkInput(input, localDate(this.clock()), !existing);
    if (problem) throw new RecordError(problem);
    const id = existing?.id ?? crypto.randomUUID();
    const memo = input.memo.trim();
    const plants = [...new Set(input.plant_ids)];
    const old = existing?.rows ?? {};
    const db = this.supabase;

    if (input.kind === "photo") {
      const patch = { plant_id: plants[0] ?? null, taken_on: input.date, note: memo || null, at_time: input.time };
      if (existing) {
        const { error } = await db.from("photos").update(patch).eq("id", id);
        if (error) throw new Error("photo record could not be saved");
      } else {
        await this.addPhoto(id, input.greenhouse_id, input.file!, patch);
      }
      return this.changed();
    }

    // Write the new rows first and remove left-over rows after: a failure in between never loses a record.
    let kept: string[];
    if (input.kind === "water") {
      // one watering per plant per day (unique in the database): an existing row of that day joins this record
      // deleted_at null: a watering of that plant and day in the trash is taken over by this record, as the unique key wants
      const rows = plants.map((p) => ({ plant_id: p, watered_on: input.date, group_id: id, note: memo || null, at_time: input.time, deleted_at: null }));
      const { data, error } = await db.from("water_logs").upsert(rows, { onConflict: "plant_id,watered_on" }).select("id");
      if (error) throw new Error("watering could not be saved");
      kept = data.map((r) => r.id as string);
    } else {
      const targets: (string | null)[] = plants.length ? plants : [null];
      const common = { workbench_id: input.greenhouse_id, on_date: input.date, group_id: id, at_time: input.time };
      const rows = targets.map((p) => ({
        id: old[p ?? ""] ?? (targets.length === 1 && !existing ? id : crypto.randomUUID()),
        plant_id: p,
        ...common,
        ...(input.kind === "comment"
          ? { text: memo }
          : {
              type: CARE_TYPE[input.kind],
              text: memo || null,
              amount: input.kind === "fertilizer" ? input.amount : null,
              unit: input.kind === "fertilizer" && input.amount !== null ? input.unit?.trim() || null : null,
            }),
      }));
      const { error } = await db.from(input.kind === "comment" ? "day_comments" : "care_logs").upsert(rows);
      if (error) throw new Error("record could not be saved");
      kept = rows.map((r) => r.id);
    }
    const gone = Object.values(old).filter((rowId) => !kept.includes(rowId));
    if (gone.length) {
      const { error } = await db.from(tableOf(input.kind)).delete().in("id", gone);
      if (error) throw new Error("old rows could not be removed");
    }
    this.changed();
  }

  private async addPhoto(id: string, greenhouseId: string, file: Blob, patch: Row) {
    const { data } = await this.supabase.auth.getSession();
    const userId = data.session?.user.id;
    if (!userId) throw new Error("not signed in");
    let prepared;
    try {
      prepared = await preparePhoto(file); // upright, resized, location data dropped
    } catch {
      throw new RecordError("사진을 읽지 못했어요. 다른 사진으로 해 보세요");
    }
    const path = `${userId}/${greenhouseId}/${String(patch.taken_on).slice(0, 7)}/${id}.jpg`;
    const up = await this.supabase.storage.from(BUCKET).upload(path, prepared.blob, { contentType: "image/jpeg" });
    if (up.error) throw new Error("photo upload failed");
    const row = await this.supabase.from("photos").insert({
      id,
      workbench_id: greenhouseId,
      kind: "plant",
      storage_path: path,
      width: prepared.width,
      height: prepared.height,
      ...patch,
    });
    if (row.error) {
      await this.supabase.storage.from(BUCKET).remove([path]); // do not leave a file without a row
      throw new Error("photo record failed");
    }
    // fire and forget: the record is saved; the measurement fills in an observation later (D79)
    const photo = { id, path, plant_id: (patch.plant_id as string | null) ?? null, taken_on: String(patch.taken_on) };
    this.measuring = measurePlantPhoto(this.supabase, this.measureUrl, photo, this.fetchFn).then((status) => {
      if (status === "done") this.changed();
      return status;
    });
  }

  /** The last measurement started by addPhoto (tests wait on it). */
  measuring: Promise<string> = Promise.resolve("none");

  async remove(record: RecordItem) {
    if (record.readonly) throw new RecordError("자동으로 생긴 기록은 여기서 지울 수 없어요");
    // into the trash: the rows are marked, the photo file stays until the owner deletes it finally (purge)
    const { error } = await this.supabase
      .from(tableOfItem(record))
      .update({ deleted_at: this.clock().toISOString() })
      .in("id", record.kind === "photo" ? [record.id] : Object.values(record.rows ?? {}));
    if (error) throw new Error("record could not be removed");
    this.changed();
  }

  async photoUrls(photos: string[]) {
    if (photos.length === 0) return {};
    const { data, error } = await this.supabase.storage.from(BUCKET).createSignedUrls(photos, SIGNED_URL_SECONDS);
    if (error) throw new Error("photo links failed");
    return Object.fromEntries(data.filter((d) => d.path && d.signedUrl).map((d) => [d.path as string, d.signedUrl as string]));
  }
}

function tableOf(kind: RecordKind): string {
  return kind === "water" ? "water_logs" : kind === "comment" ? "day_comments" : "care_logs";
}

