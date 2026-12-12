// The one data interface the shelf-scan screens use.
//   signed in            -> BackendRepository on Supabase + the analysis server (decision D64)
//   dev demo entry (D63) -> FixtureRepository (fake data in the browser)
// Screens never import either class; they call getRepository().
import { SUPABASE_PUBLISHABLE_KEY, SUPABASE_URL } from "@/lib/supabase/env";
import { BackendRepository } from "./backend-repository";
import type { Greenhouse, OwnerAction, PlaceKind, Plant, ScanRecord, ShelfScanFixture } from "./contract";
import { FixtureRepository } from "./fixture-repository";
import type { ItemAction, MissingAction, PlantPatch } from "./logic";
import type { GreenhousePatch } from "./place";
import { hasSessionCookie } from "./session-cookie";
import { SupabaseStore } from "./supabase-store";

export interface NewGreenhouse {
  name: string;
  /** '창가' | '인공광' | '둘 다' */
  light: string;
  rows: number;
  slots: number;
  kind?: PlaceKind;
}

export interface ShelfScanRepository {
  /** "fixture": fake data in this browser. "backend": the signed-in user's saved data. */
  readonly mode: "fixture" | "backend";
  listGreenhouses(): Promise<Greenhouse[]>;
  getGreenhouse(id: string): Promise<Greenhouse | null>;
  /** Returns the new greenhouse id. */
  createGreenhouse(input: NewGreenhouse): Promise<string>;
  /** Rename, change kind or archive a place. Throws PlaceError with the line to show when refused. */
  updateGreenhouse(id: string, patch: GreenhousePatch): Promise<void>;
  /** Active and archived plants of one greenhouse. */
  listPlants(greenhouseId: string): Promise<{ active: Plant[]; archived: Plant[] }>;
  /** Newest first. */
  listScans(greenhouseId: string): Promise<ScanRecord[]>;
  getScan(scanId: string): Promise<ScanRecord | null>;
  /** Sends the photo for analysis and registers the auto items. Returns the new scan id.
   *  `expectedPots`: the owner's typed "pots in this photo" (D99), null = not given. */
  /** `signal`: "취소" — once aborted, nothing is saved (the analysis may still finish on the server). */
  startScan(greenhouseId: string, photo: Blob | null, expectedPots?: number | null, hold?: boolean, signal?: AbortSignal): Promise<string>;
  applyOwnerAction(scanId: string, itemId: string, action: ItemAction): Promise<void>;
  resolveMissing(scanId: string, plantId: string, action: MissingAction): Promise<void>;
  canUndo(scanId: string): Promise<boolean>;
  /** Only the scan the owner saw (D129): if another device scanned since, canUndo refuses. */
  undoScan(scanId: string): Promise<void>;
  archivePlant(plantId: string, reason: string): Promise<void>;
  restorePlant(plantId: string): Promise<void>;
  /** D107: move active plants to another place. Returns the places they came from (for 되돌리기). */
  movePlants(plantIds: string[], toGreenhouseId: string): Promise<{ from: string[] }>;
  updatePlant(plantId: string, patch: PlantPatch): Promise<void>;
  listActions(): Promise<OwnerAction[]>;
  /** Called after every change; returns an unsubscribe function. */
  subscribe(listener: () => void): () => void;
  /** Fixture only (dev "데모 초기화"). */
  reset?(): Promise<void>;
}

let repo: ShelfScanRepository | null = null;

/** Browser-only singleton. */
export function getRepository(): ShelfScanRepository {
  if (repo) return repo;
  const signedIn = SUPABASE_PUBLISHABLE_KEY !== "" && hasSessionCookie(document.cookie, SUPABASE_URL);
  if (signedIn) {
    repo = new BackendRepository(new SupabaseStore());
    return repo;
  }
  // Signed-out visitors only get here through the development demo entry (proxy.ts, D63).
  let storage: Storage | null = null;
  try {
    storage = window.localStorage;
  } catch {
    storage = null; // private mode or blocked storage: demo state lives in memory only
  }
  repo = new FixtureRepository(async () => {
    const res = await fetch("/demo/shelf_scan_fixture.json");
    if (!res.ok) throw new Error(`fixture ${res.status}`);
    return (await res.json()) as ShelfScanFixture;
  }, storage);
  return repo;
}
