// The one data interface of the 기록 tab, with the same switch as the scan screens (lib/scan/repository.ts):
//   signed in            -> SupabaseRecords (the owner's saved records)
//   dev demo entry (D63) -> FixtureRecords (fake records in this browser)
import { SUPABASE_PUBLISHABLE_KEY, SUPABASE_URL } from "@/lib/supabase/env";
import { getRepository } from "@/lib/scan/repository";
import { hasSessionCookie } from "@/lib/scan/session-cookie";
import { FixtureRecords } from "./fixture-records";
import { SupabaseRecords } from "./supabase-records";
import type { PlantCare, RecordInput, RecordItem, Scope, TrashEntry } from "./types";

export interface RecordsRepository {
  readonly mode: "fixture" | "backend";
  /** Every record with from <= date <= to. At most one query per kind. */
  listRange(scope: Scope, from: string, to: string): Promise<RecordItem[]>;
  /** Whole days before `before`, newest first, about `limit` records. nextBefore null = nothing older. */
  listPage(scope: Scope, before: string, limit: number): Promise<{ items: RecordItem[]; nextBefore: string | null }>;
  /** plant id -> the values the watering due date needs. */
  plantCare(): Promise<Record<string, PlantCare>>;
  /** Adds a record, or changes `existing`. Throws RecordError with the line to show when the input is refused. */
  save(input: RecordInput, existing?: RecordItem): Promise<void>;
  /** Moves the record to the trash (휴지통, D70); its photo file stays until it is finally deleted there. */
  remove(record: RecordItem): Promise<void>;
  /** plant id -> date of its latest watering, however old (not only the month on screen). */
  lastWaterings(): Promise<Record<string, string>>;
  /** Newest first. */
  listTrash(): Promise<TrashEntry[]>;
  /** Back where it was. Returns a line to show when something could not be put back exactly. Throws RecordError when refused. */
  restore(entry: TrashEntry): Promise<string | null>;
  /** Final delete, the photo file included. Cannot be undone. */
  purge(entry: TrashEntry): Promise<void>;
  /** Stored photo -> a URL the browser can show. */
  photoUrls(photos: string[]): Promise<Record<string, string>>;
  subscribe(listener: () => void): () => void;
  /** Fixture only (dev "데모 초기화"). */
  reset?(): Promise<void>;
}

let repo: RecordsRepository | null = null;

/** Browser-only singleton. */
export function getRecordsRepository(): RecordsRepository {
  if (repo) return repo;
  const signedIn = SUPABASE_PUBLISHABLE_KEY !== "" && hasSessionCookie(document.cookie, SUPABASE_URL);
  if (signedIn) {
    const backend = new SupabaseRecords();
    getRepository().subscribe(() => backend.changed()); // a scan or an undo changes the automatic rows
    return (repo = backend);
  }
  let storage: Storage | null = null;
  try {
    storage = window.localStorage;
  } catch {
    storage = null;
  }
  const scans = getRepository();
  const fixture = new FixtureRecords(storage, async () => {
    const all = await Promise.all((await scans.listGreenhouses()).map((g) => scans.listScans(g.id)));
    return all.flat();
  });
  scans.subscribe(() => fixture.changed());
  return (repo = fixture);
}
