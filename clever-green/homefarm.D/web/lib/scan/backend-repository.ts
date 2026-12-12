// ShelfScanRepository on a real backend (decision D64). The rules are the same pure functions the fixture uses
// (logic.ts); this class only loads the state, runs a rule, and saves what changed in ONE call (ShelfStore.save
// -> Postgres function save_shelf_state), so a change is never half-written.
import type { Greenhouse, OwnerAction, Plant, Scan, ScanRecord, ShapesAnswer } from "./contract";
import { legacyCropId } from "./crops";
import {
  applyScan,
  archivePlant,
  canUndo,
  withShapes,
  ownerAction,
  resolveMissing,
  restorePlant,
  undoScan,
  updatePlant,
  type DemoState,
  type ItemAction,
  type MissingAction,
  type PlantPatch,
} from "./logic";
import { checkMove, checkPlace, type GreenhousePatch } from "./place";
import type { NewGreenhouse, ShelfScanRepository } from "./repository";

/** The workbench changed since it was read (another tab or device saved first). */
export class StaleStateError extends Error {
  constructor() {
    super("stale_state");
  }
}

export interface LoadedState {
  /** Everything of the signed-in user. `actions` is always empty here: actions are append-only rows. */
  state: DemoState;
  /** workbench id -> change counter read from the database. */
  versions: Record<string, number>;
}

/** What one rule call changed. Everything in it is saved together or not at all. */
export interface ShelfChange {
  versions: Record<string, number>;
  scans: ScanRecord[];
  plants: Plant[];
  deletedPlantIds: string[];
  actions: OwnerAction[];
}

export interface AnalyzeRequest {
  shelf_id: string;
  photo_path: string | null;
  /** Active plants of the shelf, so the analysis can answer same_plant / missing_now. */
  plants: { plant_id: string; row: number | null; slot: number | null; crop: string | null }[];
  /** Number of earlier scans of this shelf that were not undone. Only the test stub uses it. */
  scan_index: number;
  /** Old flow (D68) only: rows x slots. The places flow (D106) sends none: no slots, no matching. */
  grid?: { rows: number; slots: number };
  /** The owner's typed "pots in this photo" (D99), 1–99; null = not given. Flag only: the boxes do not change. */
  expected_pots: number | null;
}

/** Storage and network behind the repository. SupabaseStore is the real one; tests use an in-memory one. */
export interface ShelfStore {
  load(): Promise<LoadedState>;
  save(change: ShelfChange): Promise<void>;
  createGreenhouse(input: NewGreenhouse): Promise<string>;
  updateGreenhouse(id: string, patch: GreenhousePatch): Promise<void>;
  /** move_plants(): returns the places the plants came from. */
  movePlants(plantIds: string[], to: string): Promise<string[]>;
  uploadScanPhoto(greenhouseId: string, photo: Blob): Promise<{ photoId: string; path: string }>;
  markPhoto(photoId: string, status: "done" | "failed", scanId: string | null): Promise<void>;
  analyze(request: AnalyzeRequest): Promise<Scan>;
  /** POST /v1/scan/{scan_id}/shapes (D110): shape top-3 for the boxes. */
  shapes(scanId: string, photoPath: string, items: { item_id: string; box: number[] }[]): Promise<ShapesAnswer>;
  listActions(): Promise<OwnerAction[]>;
  /** A URL the browser can show for a stored photo path. */
  photoUrl(path: string): Promise<string>;
}

/** How long several reads may share one load of the state. */
const LOAD_REUSE_MS = 500;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** True for a path inside the photos bucket ("<user uuid>/..."), false for a fixture photo name. */
export function isStoredPhoto(photo: string): boolean {
  return UUID.test(photo.split("/")[0] ?? "");
}

/**
 * logic.ts makes readable temporary ids ("pl-scan-001-2", the analysis scan id). The database wants UUIDs:
 * give every new plant and new scan record one and rewrite the references. The analysis answer (`rec.scan`)
 * is left exactly as received.
 */
export function assignIds(before: DemoState, after: DemoState, newId: () => string): DemoState {
  const knownPlants = new Set(before.plants.map((p) => p.plant_id));
  const knownScans = new Set(before.scans.map((r) => r.scan_id));
  const plantIds = new Map<string, string>();
  const scanIds = new Map<string, string>();
  for (const p of after.plants) if (!knownPlants.has(p.plant_id) && !UUID.test(p.plant_id)) plantIds.set(p.plant_id, newId());
  for (const r of after.scans) if (!knownScans.has(r.scan_id) && !UUID.test(r.scan_id)) scanIds.set(r.scan_id, newId());
  if (plantIds.size === 0 && scanIds.size === 0) return after;

  const plant = (id: string | null) => (id == null ? id : (plantIds.get(id) ?? id));
  const scan = (id: string | null) => (id == null ? id : (scanIds.get(id) ?? id));
  return {
    greenhouses: after.greenhouses,
    plants: after.plants.map((p) => ({ ...p, plant_id: plant(p.plant_id)!, created_by_scan: scan(p.created_by_scan) })),
    scans: after.scans.map((r) => ({
      ...r,
      scan_id: scan(r.scan_id)!,
      items: r.items.map((x) => ({ ...x, plant_id: plant(x.plant_id) })),
      missing: r.missing.map((m) => ({ ...m, plant_id: plant(m.plant_id)! })),
    })),
    actions: after.actions.map((a) => ({ ...a, plant_id: plant(a.plant_id), scan_id: scan(a.scan_id) })),
  };
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** What has to be written to turn `before` into `after`, and which workbenches that touches. */
export function diffStates(before: DemoState, after: DemoState, versions: Record<string, number>): ShelfChange | null {
  const oldPlants = new Map(before.plants.map((p) => [p.plant_id, p]));
  const newPlants = new Map(after.plants.map((p) => [p.plant_id, p]));
  const plants = after.plants.filter((p) => !same(oldPlants.get(p.plant_id), p));
  const deleted = before.plants.filter((p) => !newPlants.has(p.plant_id));
  const oldScans = new Map(before.scans.map((r) => [r.scan_id, r]));
  const scans = after.scans.filter((r) => {
    const o = oldScans.get(r.scan_id);
    return !o || !same([o.items, o.missing, o.undone_at], [r.items, r.missing, r.undone_at]);
  });
  const actions = after.actions.slice(before.actions.length);
  if (plants.length + deleted.length + scans.length + actions.length === 0) return null;

  const touched = new Set<string>();
  for (const p of plants) {
    touched.add(p.greenhouse_id);
    const o = oldPlants.get(p.plant_id);
    if (o) touched.add(o.greenhouse_id); // a move between greenhouses changes both
  }
  for (const p of deleted) touched.add(p.greenhouse_id);
  for (const r of scans) touched.add(r.greenhouse_id);
  if (touched.size === 0) {
    // Only an action record changed (cannot happen with today's rules); attach it to its scan's greenhouse.
    for (const r of after.scans) if (actions.some((a) => a.scan_id === r.scan_id)) touched.add(r.greenhouse_id);
  }
  const used: Record<string, number> = {};
  for (const id of touched) {
    if (!(id in versions)) throw new Error(`unknown greenhouse ${id}`);
    used[id] = versions[id];
  }
  return { versions: used, scans, plants, deletedPlantIds: deleted.map((p) => p.plant_id), actions };
}

export class BackendRepository implements ShelfScanRepository {
  readonly mode = "backend" as const;
  private listeners = new Set<() => void>();
  private photoUrls = new Map<string, Promise<string>>();
  /** Photos already uploaded in this page, so "분석 다시 시도" does not upload the same file twice. */
  private uploaded = new WeakMap<Blob, { photoId: string; path: string }>();

  constructor(
    private store: ShelfStore,
    private clock: () => Date = () => new Date(),
    private newId: () => string = () => crypto.randomUUID(),
  ) {}

  private now() {
    return this.clock().toISOString();
  }

  /** Reads within LOAD_REUSE_MS share one load (a screen asks for several things at once). Writes always reload. */
  private recent: { at: number; loaded: Promise<LoadedState> } | null = null;

  private read(): Promise<LoadedState> {
    const t = Date.now();
    if (!this.recent || t - this.recent.at > LOAD_REUSE_MS) {
      const loaded = this.store.load();
      this.recent = { at: t, loaded };
      loaded.catch(() => {
        if (this.recent?.loaded === loaded) this.recent = null;
      });
    }
    return this.recent.loaded;
  }

  private notify() {
    this.listeners.forEach((f) => f());
  }

  /** Load, apply one rule, save the difference. One retry when another tab or device saved in between. */
  private async mutate(rule: (s: DemoState, now: string) => DemoState): Promise<DemoState> {
    for (let attempt = 0; ; attempt++) {
      const { state, versions } = await this.store.load();
      const next = assignIds(state, rule(state, this.now()), this.newId);
      const change = diffStates(state, next, versions);
      if (!change) return next;
      try {
        await this.store.save(change);
        this.recent = null;
        this.notify();
        return next;
      } catch (e) {
        if (!(e instanceof StaleStateError) || attempt >= 1) throw e;
      }
    }
  }

  /** Replace a stored photo path by a URL the browser can load (the fixture name is left alone). */
  private async withPhotoUrl(rec: ScanRecord): Promise<ScanRecord> {
    const photo = rec.scan.photo;
    if (!isStoredPhoto(photo)) return rec;
    let url = this.photoUrls.get(photo);
    if (!url) {
      url = this.store.photoUrl(photo);
      this.photoUrls.set(photo, url);
    }
    try {
      return { ...rec, scan: { ...rec.scan, photo: await url } };
    } catch {
      this.photoUrls.delete(photo);
      return rec;
    }
  }

  async listGreenhouses(): Promise<Greenhouse[]> {
    return (await this.read()).state.greenhouses;
  }

  async getGreenhouse(id: string) {
    return (await this.listGreenhouses()).find((g) => g.id === id) ?? null;
  }

  async createGreenhouse(input: NewGreenhouse) {
    checkPlace((await this.read()).state.greenhouses, null, { name: input.name });
    const id = await this.store.createGreenhouse({ ...input, name: input.name.trim() });
    this.recent = null;
    this.notify();
    return id;
  }

  async updateGreenhouse(id: string, patch: GreenhousePatch) {
    const { state } = await this.read();
    checkPlace(state.greenhouses, id, patch, state.plants.filter((p) => p.greenhouse_id === id && p.status === "active").length);
    await this.store.updateGreenhouse(id, patch.name === undefined ? patch : { ...patch, name: patch.name.trim() });
    this.recent = null;
    this.notify();
  }

  async movePlants(plantIds: string[], to: string) {
    checkMove((await this.read()).state, plantIds, to);
    const from = await this.store.movePlants(plantIds, to);
    this.recent = null;
    this.notify();
    return { from };
  }

  async listPlants(greenhouseId: string) {
    const mine = (await this.read()).state.plants.filter((p) => p.greenhouse_id === greenhouseId);
    return { active: mine.filter((p) => p.status === "active"), archived: mine.filter((p) => p.status === "archived") };
  }

  async listScans(greenhouseId: string) {
    const recs = (await this.read()).state.scans.filter((r) => r.greenhouse_id === greenhouseId).reverse();
    return Promise.all(recs.map((r) => this.withPhotoUrl(r)));
  }

  async getScan(scanId: string) {
    const rec = (await this.read()).state.scans.find((r) => r.scan_id === scanId);
    return rec ? this.withPhotoUrl(rec) : null;
  }

  /**
   * 1. the photo is saved first (so a failed analysis can be retried without losing it),
   * 2. the analysis server answers, 3. the answer is applied with the same rules as the demo and saved.
   */
  async startScan(greenhouseId: string, photo: Blob | null, expectedPots: number | null = null, hold = false, signal?: AbortSignal) {
    let saved: { photoId: string; path: string } | null = null;
    if (photo) {
      saved = this.uploaded.get(photo) ?? (await this.store.uploadScanPhoto(greenhouseId, photo));
      this.uploaded.set(photo, saved);
    }
    const { state } = await this.store.load();
    const request: AnalyzeRequest = {
      shelf_id: greenhouseId,
      photo_path: saved?.path ?? null,
      plants: state.plants
        .filter((p) => p.greenhouse_id === greenhouseId && p.status === "active")
        .map((p) => ({ plant_id: p.plant_id, row: p.row, slot: p.slot, crop: legacyCropId(p.crop) })), // the analysis server takes the old crop ids
      scan_index: state.scans.filter((r) => r.greenhouse_id === greenhouseId && !r.undone_at).length,
      expected_pots: expectedPots,
    };

    let answer: Scan;
    try {
      answer = await this.store.analyze(request);
    } catch (e) {
      if (saved) await this.store.markPhoto(saved.photoId, "failed", null).catch(() => undefined);
      throw e;
    }

    // D110: shape step after the finder (the typed count is a flag only, D99, so the boxes are final here).
    // A failed call never stops the registration: the items just carry no suggestion.
    const boxes = answer.items.flatMap((it) => (it.canopy_box ? [{ item_id: it.item_id, box: it.canopy_box }] : []));
    if (saved && boxes.length > 0) {
      const shapes = await this.store
        .shapes(answer.scan_id, saved.path, boxes)
        .catch((): ShapesAnswer => ({ shape_model: null, shape_status: "unreachable", items: [] }));
      answer = withShapes(answer, shapes);
    }

    if (signal?.aborted) {
      // "취소" while the server worked: keep nothing (D129 survey #2)
      if (saved) await this.store.markPhoto(saved.photoId, "failed", null).catch(() => undefined);
      signal.throwIfAborted();
    }
    let next: DemoState;
    try {
      next = await this.mutate((s, now) => applyScan(s, greenhouseId, { ...answer, taken_at: now }, now, hold).state);
    } catch (e) {
      if (saved) await this.store.markPhoto(saved.photoId, "failed", null).catch(() => undefined); // not left "pending"
      throw e;
    }
    // applyScan's own id was temporary; the saved record is the newest one of this greenhouse.
    const scanId = next.scans.filter((r) => r.greenhouse_id === greenhouseId).at(-1)!.scan_id;
    if (saved) await this.store.markPhoto(saved.photoId, "done", scanId).catch(() => undefined);
    return scanId;
  }

  async applyOwnerAction(scanId: string, itemId: string, action: ItemAction) {
    await this.mutate((s, now) => ownerAction(s, scanId, itemId, action, now));
  }

  async resolveMissing(scanId: string, plantId: string, action: MissingAction) {
    await this.mutate((s, now) => resolveMissing(s, scanId, plantId, action, now));
  }

  async canUndo(scanId: string) {
    return canUndo((await this.read()).state, scanId, this.clock().getTime());
  }

  async undoScan(scanId: string) {
    await this.mutate((s, now) => undoScan(s, scanId, now));
  }

  async archivePlant(plantId: string, reason: string) {
    await this.mutate((s, now) => archivePlant(s, plantId, reason, now));
  }

  async restorePlant(plantId: string) {
    await this.mutate((s, now) => restorePlant(s, plantId, now));
  }

  async updatePlant(plantId: string, patch: PlantPatch) {
    await this.mutate((s, now) => updatePlant(s, plantId, patch, now));
  }

  listActions() {
    return this.store.listActions();
  }

  subscribe(listener: () => void) {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }
}
