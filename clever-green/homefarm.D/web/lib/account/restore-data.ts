// "파일에서 되살리기" (D73): puts the rows and photos of a "내 데이터 내려받기" zip back into the signed-in account.
// Rows go through import_my_data() in one transaction (all or nothing, never overwrites, refuses another account's
// rows); photos are then uploaded into the user's own Storage folder without overwriting a file that is there.
import type { SupabaseClient } from "@supabase/supabase-js";
import { DATA_FILE, EXPORT_TABLES } from "./export-data";
import { PHOTO_BUCKET } from "./storage-list";
import { unzipStore } from "./zip";

/** A refusal the owner can act on; the message is shown as is. */
export class RestoreError extends Error {}

export interface RestoreResult {
  added: number;
  skipped: number;
  placeCleared: number;
  photos: { added: number; skipped: number; failed: string[] };
}

type ImportAnswer = Record<string, { added: number; skipped: number }> & { place_cleared?: number };

/** The data file inside the zip, checked before anything is written. */
export function readBackup(zip: Uint8Array): { tables: Record<string, unknown[]>; photos: Map<string, Uint8Array> } {
  let files: Map<string, Uint8Array>;
  try {
    files = unzipStore(zip);
  } catch {
    throw new RestoreError("이 앱의 \"내 데이터 내려받기\" 로 받은 zip 파일만 되살릴 수 있어요 (압축을 풀었다 다시 묶은 파일은 안 돼요).");
  }
  const raw = files.get(DATA_FILE);
  let data: { kind?: unknown; version?: unknown; tables?: unknown } | null = null;
  try {
    data = raw ? JSON.parse(new TextDecoder().decode(raw)) : null;
  } catch {
    data = null;
  }
  if (!data || data.kind !== "clever-green-export" || data.version !== 1 || typeof data.tables !== "object" || data.tables === null) {
    throw new RestoreError("파일 안에 내려받은 데이터가 없거나 모르는 형식이에요.");
  }
  const src = data.tables as Record<string, unknown>;
  const tables = Object.fromEntries(EXPORT_TABLES.map((t) => [t, Array.isArray(src[t]) ? src[t] : []]));
  const photos = new Map([...files].filter(([name]) => name.startsWith("photos/") && !name.split("/").includes("..") && name.length > 7));
  return { tables, photos };
}

export async function restoreFromZip(
  supabase: SupabaseClient,
  zip: Uint8Array,
  onPhoto: (done: number, total: number) => void = () => {},
): Promise<RestoreResult> {
  const { tables, photos } = readBackup(zip);
  const { data: who } = await supabase.auth.getUser();
  if (!who.user) throw new RestoreError("로그인이 풀렸어요. 다시 로그인해 주세요.");

  const { data, error } = await supabase.rpc("import_my_data", { p_tables: tables });
  if (error) {
    if (error.code === "23505" && error.message === "place_name_taken") {
      // D129: stop and say which name, nothing restored
      throw new RestoreError(`같은 이름의 장소가 있어요: ${error.details}. 이름을 바꾼 뒤 다시 복원해 주세요.`);
    }
    if (error.code === "42501" || error.code === "23503") {
      throw new RestoreError("이 파일에는 다른 계정의 데이터가 들어 있어서 하나도 되살리지 않았어요. 내 계정에서 받은 파일인지 확인해 주세요.");
    }
    throw new RestoreError("되살리지 못했어요. 아무것도 바뀌지 않았어요. 잠시 뒤 다시 해 주세요.");
  }
  const answer = data as ImportAnswer;
  let added = 0;
  let skipped = 0;
  for (const t of EXPORT_TABLES) {
    added += answer[t]?.added ?? 0;
    skipped += answer[t]?.skipped ?? 0;
  }

  const result: RestoreResult = { added, skipped, placeCleared: answer.place_cleared ?? 0, photos: { added: 0, skipped: 0, failed: [] } };
  let done = 0;
  for (const [name, bytes] of photos) {
    onPhoto(done++, photos.size);
    const path = `${who.user.id}/${name.slice("photos/".length)}`;
    const up = await supabase.storage.from(PHOTO_BUCKET).upload(path, new Blob([bytes as Uint8Array<ArrayBuffer>]), { contentType: "image/jpeg", upsert: false });
    if (!up.error) result.photos.added++;
    else if (/exist|duplicate/i.test(up.error.message)) result.photos.skipped++; // already there: never overwritten
    else result.photos.failed.push(name);
  }
  onPhoto(photos.size, photos.size);
  return result;
}
