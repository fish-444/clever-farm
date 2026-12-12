// "내 데이터 내려받기" (D70, D72): one .zip with the signed-in user's own rows as JSON and every photo file in the
// user's own Storage folder (record photos and scan photos). Read in the browser with the user's session, so Row
// Level Security decides what is in it (never a service key).
// shortcut: everything is held in browser memory until the zip is saved; upgrade to a streamed zip if accounts
// reach hundreds of MB of photos.
import type { SupabaseClient } from "@supabase/supabase-js";
import { listAll, PHOTO_BUCKET } from "./storage-list";
import { zipStore } from "./zip";

type Row = Record<string, unknown>;

/** Greenhouses, plants, records, scans and the owner-action history. */
export const EXPORT_TABLES = ["workbenches", "plants", "water_logs", "care_logs", "day_comments", "photos", "observations", "scans", "corrections"] as const;
/** Rows per request: the API returns at most 1000 at a time. */
const PAGE = 1000;

export interface ExportFile {
  kind: "clever-green-export";
  version: 1;
  exported_at: string;
  note: string;
  counts: Record<string, number>;
  photo_paths: string[];
  /** Files inside the zip under photos/ (their Storage path without the user folder). */
  photo_files?: string[];
  /** Files that could not be read when exporting; their rows are still in `tables`. */
  missing_photos?: string[];
  tables: Record<string, Row[]>;
}

export const DATA_FILE = "clever-green-data.json";

/** Every row of one table that the caller may read, page by page. */
export async function readAll(supabase: SupabaseClient, table: string): Promise<Row[]> {
  const out: Row[] = [];
  for (let from = 0; ; from += PAGE) {
    const { data, error } = await supabase.from(table).select("*").order("id").range(from, from + PAGE - 1);
    if (error) throw new Error(`${table} could not be read`);
    out.push(...(data as Row[]));
    if (data.length < PAGE) return out;
  }
}

export function buildExport(tables: Record<string, Row[]>, at: string): ExportFile {
  return {
    kind: "clever-green-export",
    version: 1,
    exported_at: at,
    note: "내 계정의 온실·식물·기록·스캔·조작 기록. 휴지통에 있는 것은 deleted_at 이 적혀 있어요. 사진 파일은 같은 zip 의 photos/ 폴더에 있어요 (photo_files). 읽지 못한 사진은 missing_photos 에 있어요.",
    counts: Object.fromEntries(Object.entries(tables).map(([t, rows]) => [t, rows.length])),
    photo_paths: (tables.photos ?? []).map((p) => p.storage_path).filter((p): p is string => typeof p === "string"),
    tables,
  };
}

export async function exportMyData(supabase: SupabaseClient, now: Date = new Date()): Promise<ExportFile> {
  const tables: Record<string, Row[]> = {};
  for (const t of EXPORT_TABLES) tables[t] = await readAll(supabase, t);
  // the nickname row too (one row, keyed by user_id, not restored: sign-up makes it)
  const prof = await supabase.from("profiles").select("nickname,created_at,updated_at");
  if (prof.error) throw new Error("profiles could not be read");
  tables.profiles = prof.data as Row[];
  return buildExport(tables, now.toISOString());
}

/** The zip: the JSON first, then photos/<path inside the user's folder>. A photo that cannot be read is listed, not fatal. */
export async function exportMyZip(
  supabase: SupabaseClient,
  now: Date = new Date(),
  onPhoto: (done: number, total: number) => void = () => {},
): Promise<Uint8Array<ArrayBuffer>> {
  const { data: who } = await supabase.auth.getUser();
  if (!who.user) throw new Error("not signed in");
  const data = await exportMyData(supabase, now);
  const paths = await listAll(supabase, who.user.id);
  const photos: { name: string; data: Uint8Array }[] = [];
  const missing: string[] = [];
  for (const [i, path] of paths.entries()) {
    onPhoto(i, paths.length);
    const { data: blob, error } = await supabase.storage.from(PHOTO_BUCKET).download(path);
    if (error || !blob) missing.push(path);
    else photos.push({ name: `photos/${path.slice(who.user.id.length + 1)}`, data: new Uint8Array(await blob.arrayBuffer()) });
  }
  onPhoto(paths.length, paths.length);
  const json = { ...data, photo_files: photos.map((p) => p.name), missing_photos: missing };
  return zipStore([{ name: DATA_FILE, data: new TextEncoder().encode(JSON.stringify(json, null, 1)) }, ...photos], now);
}
