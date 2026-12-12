import { describe, expect, it } from "vitest";
import fixtureJson from "../../../mockup/demo/shelf_scan_fixture.json";
import {
  assignIds,
  BackendRepository,
  diffStates,
  isStoredPhoto,
  StaleStateError,
  type AnalyzeRequest,
  type LoadedState,
  type ShelfChange,
  type ShelfStore,
} from "./backend-repository";
import type { OwnerAction, Plant, Scan, ScanRecord, ShelfScanFixture } from "./contract";
import { chooseCrop } from "./crops";
import { FixtureRepository } from "./fixture-repository";
import { fitInside } from "./prepare-photo";
import type { NewGreenhouse } from "./repository";
import { RESCAN_REASON, scanInto } from "./logic";
import { hasSessionCookie } from "./session-cookie";

const fixture = fixtureJson as unknown as ShelfScanFixture;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const GH = "00000000-0000-4000-8000-0000000000a1";
const GH2 = "00000000-0000-4000-8000-0000000000a2";

/** Where the fixture expects each of its plants to stand before the second scan: seed plants and scan-001 items. */
const FIXTURE_PLACES = new Map<string, [number, number]>();
for (const p of fixture.demo_seed.plants) if (p.row != null && p.slot != null) FIXTURE_PLACES.set(p.plant_id, [p.row, p.slot]);
for (const it of fixture.scans[0].items) {
  FIXTURE_PLACES.set(`pl-${fixture.scans[0].scan_id}-${it.item_id}`, [it.row, it.slot]);
  if (it.plant_id) FIXTURE_PLACES.set(it.plant_id, [it.row, it.slot]);
}

/** In-memory stand-in for Supabase that enforces the same rules as save_shelf_state(). */
class MemoryStore implements ShelfStore {
  greenhouses = [
    { id: GH, name: "선반", rows: 3, slots: 5, width_cm: null, depth_cm: null, light: "인공광" },
    { id: GH2, name: "창가", rows: 2, slots: 4, width_cm: null, depth_cm: null, light: "창가" },
  ];
  plants: Plant[] = [];
  scans: ScanRecord[] = [];
  actions: OwnerAction[] = [];
  versions: Record<string, number> = { [GH]: 0, [GH2]: 0 };
  photos = new Map<string, { status: string; scanId: string | null }>();
  saves: ShelfChange[] = [];
  analyzeRequests: AnalyzeRequest[] = [];
  uploads = 0;
  failAnalyze = false;
  /** Called once just before the next save: lets a test simulate another device saving first. */
  beforeSave: (() => void) | null = null;

  async load(): Promise<LoadedState> {
    return structuredClone({
      state: { greenhouses: this.greenhouses, plants: this.plants, scans: this.scans, actions: [] },
      versions: this.versions,
    });
  }

  async save(change: ShelfChange) {
    const hook = this.beforeSave;
    this.beforeSave = null;
    hook?.();
    for (const [id, v] of Object.entries(change.versions)) if (this.versions[id] !== v) throw new StaleStateError();
    for (const x of [...change.scans.map((r) => r.greenhouse_id), ...change.plants.map((p) => p.greenhouse_id)])
      if (!(x in change.versions)) throw new Error("workbench version missing");
    for (const id of change.deletedPlantIds)
      if (!this.plants.find((p) => p.plant_id === id)?.created_by_scan) throw new Error("only scan-created plants can be removed");
    for (const id of Object.keys(change.versions)) this.versions[id]++;
    for (const r of change.scans) {
      const old = this.scans.find((x) => x.scan_id === r.scan_id);
      if (old) Object.assign(old, { items: r.items, missing: r.missing, undone_at: r.undone_at });
      else this.scans.push(structuredClone(r));
    }
    for (const p of change.plants) {
      const i = this.plants.findIndex((x) => x.plant_id === p.plant_id);
      if (i >= 0) this.plants[i] = structuredClone(p);
      else this.plants.push(structuredClone(p));
    }
    this.plants = this.plants.filter((p) => !change.deletedPlantIds.includes(p.plant_id));
    this.actions.push(...structuredClone(change.actions));
    this.saves.push(structuredClone(change));
  }

  async createGreenhouse(input: NewGreenhouse) {
    const id = `00000000-0000-4000-8000-00000000000${this.greenhouses.length + 1}`;
    this.greenhouses.push({ id, name: input.name, rows: input.rows, slots: input.slots, width_cm: null, depth_cm: null, light: input.light });
    this.versions[id] = 0;
    return id;
  }

  async updateGreenhouse(id: string, patch: { name?: string; kind?: "shelf" | "window"; archived?: true }) {
    const g = this.greenhouses.find((x) => x.id === id)!;
    Object.assign(g, { name: patch.name ?? g.name, ...(patch.kind && { kind: patch.kind }), ...(patch.archived && { archived_at: "2026-12-09T00:00:00Z" }) });
  }

  async movePlants(plantIds: string[], to: string) {
    const from = new Set<string>();
    for (const p of this.plants.filter((x) => plantIds.includes(x.plant_id) && x.greenhouse_id !== to)) {
      from.add(p.greenhouse_id);
      Object.assign(p, { greenhouse_id: to, row: null, slot: null, placed_at: "2026-12-09T00:00:00Z" });
    }
    return [...from];
  }

  async uploadScanPhoto(greenhouseId: string) {
    this.uploads++;
    const photoId = `photo-${this.uploads}`;
    this.photos.set(photoId, { status: "pending", scanId: null });
    return { photoId, path: `11111111-1111-4111-8111-111111111111/${greenhouseId}/2026-12/${photoId}.jpg` };
  }

  async markPhoto(photoId: string, status: "done" | "failed", scanId: string | null) {
    this.photos.set(photoId, { status, scanId });
  }

  async analyze(request: AnalyzeRequest): Promise<Scan> {
    this.analyzeRequests.push(request);
    if (this.failAnalyze) throw new Error("network");
    const fx = structuredClone(fixture.scans[Math.min(request.scan_index, fixture.scans.length - 1)]);
    // Like the test stub server (api/scan_stub.py): the fixture's plant ids are replaced by the real plant
    // standing at the place where the fixture expects that plant.
    const real = (id: string | null) => {
      const place = id ? FIXTURE_PLACES.get(id) : undefined;
      return (place && request.plants.find((p) => p.row === place[0] && p.slot === place[1])?.plant_id) ?? id;
    };
    for (const it of fx.items) {
      it.plant_id = real(it.plant_id);
      it.candidate_plant_ids = it.candidate_plant_ids.map((id) => real(id)!);
    }
    fx.missing_now = fx.missing_now.map((id) => real(id)!);
    return { ...fx, photo: request.photo_path ?? fx.photo };
  }

  shapeCalls: { scanId: string; photoPath: string; items: { item_id: string; box: number[] }[] }[] = [];
  failShapes = false;

  async shapes(scanId: string, photoPath: string, items: { item_id: string; box: number[] }[]) {
    this.shapeCalls.push({ scanId, photoPath, items });
    if (this.failShapes) throw new Error("network");
    return {
      shape_model: "shape_probe_v2",
      shape_status: "ok" as const,
      items: items.map((it, i) => ({
        item_id: it.item_id,
        shape_top3: [{ shape: "broad_leaf", score: i === 0 ? 0.9 : 0.4 }, { shape: "fern", score: 0.05 }, { shape: "vine", score: 0.03 }],
        shape_auto: i === 0 ? "broad_leaf" : null,
      })),
    };
  }

  async listActions() {
    return this.actions;
  }

  async photoUrl(path: string) {
    return `https://signed.example/${path}?token=t`;
  }
}

function setup() {
  const store = new MemoryStore();
  let n = 0;
  const newId = () => `aaaaaaaa-0000-4000-8000-${String(++n).padStart(12, "0")}`;
  const repo = new BackendRepository(store, () => new Date("2026-12-04T03:00:00.000Z"), newId);
  return { store, repo };
}

const photo = () => new Blob(["x"], { type: "image/jpeg" });

describe("BackendRepository: a scan against the store", () => {
  it("saves the photo first, sends the shelf's active plants, and saves the applied scan in one call", async () => {
    const { store, repo } = setup();
    const scanId = await repo.startScan(GH, photo());
    expect(scanId).toMatch(UUID);
    expect(store.uploads).toBe(1);
    expect(store.analyzeRequests[0]).toMatchObject({ shelf_id: GH, plants: [], scan_index: 0 });
    expect(store.analyzeRequests[0].grid).toBeUndefined(); // D106: no slots, no matching
    expect(store.analyzeRequests[0].photo_path).toContain(`/${GH}/`);
    expect(store.analyzeRequests[0].expected_pots).toBeNull(); // empty field = request as before (D99)
    expect(store.saves).toHaveLength(1);
    expect(store.saves[0].scans).toHaveLength(1);
    expect(store.versions[GH]).toBe(1);
    expect(store.photos.get("photo-1")).toEqual({ status: "done", scanId });
  });

  it("gives every new plant and the scan a UUID and keeps the analysis answer untouched", async () => {
    const { store, repo } = setup();
    const scanId = await repo.startScan(GH, null);
    const rec = store.scans[0];
    expect(rec.scan_id).toBe(scanId);
    expect(rec.scan.scan_id).toBe("scan-001"); // the id the analysis sent stays in the stored answer
    expect(store.plants.length).toBeGreaterThan(0);
    for (const p of store.plants) {
      expect(p.plant_id).toMatch(UUID);
      expect(p.created_by_scan).toBe(scanId);
      expect(p.greenhouse_id).toBe(GH);
    }
    const linked = rec.items.filter((x) => x.plant_id).map((x) => x.plant_id);
    expect(linked.every((id) => store.plants.some((p) => p.plant_id === id))).toBe(true);
  });

  it("behaves like the fixture repository for the same answers (same marks, names and places)", async () => {
    const { store, repo } = setup();
    const fx = new FixtureRepository(async () => ({ demo_seed: { greenhouses: fixture.demo_seed.greenhouses, plants: [] }, scans: fixture.scans }), null, () => new Date("2026-12-04T03:00:00.000Z"));
    const a = await repo.startScan(GH, null);
    const b = await fx.startScan("gh-a", null);
    const shape = (r: ScanRecord | null) => r!.items.map((x) => [x.item_id, x.mark, x.row, x.slot, x.is_new, x.plant_id !== null]);
    expect(shape(await repo.getScan(a))).toEqual(shape(await fx.getScan(b)));
    const names = (ps: Plant[]) => ps.map((p) => [p.name, p.crop, p.row, p.slot, p.registered_by]).sort();
    expect(names(store.plants)).toEqual(names((await fx.listPlants("gh-a")).active));
  });

  it("analysis failure: the photo stays saved and marked failed, nothing else is written; a retry does not upload again", async () => {
    const { store, repo } = setup();
    const file = photo();
    store.failAnalyze = true;
    await expect(repo.startScan(GH, file)).rejects.toThrow();
    expect(store.photos.get("photo-1")).toEqual({ status: "failed", scanId: null });
    expect(store.saves).toHaveLength(0);
    expect(store.plants).toHaveLength(0);
    store.failAnalyze = false;
    const scanId = await repo.startScan(GH, file);
    expect(store.uploads).toBe(1);
    expect(store.photos.get("photo-1")).toEqual({ status: "done", scanId });
  });

  it("re-scan sends the active plants and the scan index", async () => {
    const { store, repo } = setup();
    await repo.startScan(GH, null);
    const active = store.plants.filter((p) => p.status === "active").length;
    await repo.startScan(GH, null);
    expect(store.analyzeRequests[1].scan_index).toBe(1);
    expect(store.analyzeRequests[1].plants).toHaveLength(active);
    expect(store.analyzeRequests[1].plants[0]).toHaveProperty("row");
  });
});

describe("BackendRepository: owner actions, undo, archive", () => {
  it("an owner action saves the changed plant, the scan's item state and the action records together", async () => {
    const { store, repo } = setup();
    const scanId = await repo.startScan(GH, null);
    const rec = (await repo.getScan(scanId))!;
    const check = rec.items.find((x) => x.mark === "needs_check" && x.crop === null)!;
    await repo.applyOwnerAction(scanId, check.item_id, { kind: "crop", crop: chooseCrop("fruit_veg", "토마토") });
    const change = store.saves.at(-1)!;
    expect(change.scans.map((r) => r.scan_id)).toEqual([scanId]);
    expect(change.plants).toHaveLength(1);
    expect(change.plants[0]).toMatchObject({ crop: { group: "fruit_veg", name: "토마토", shape: "bush_fruit" }, registered_by: "owner" });
    expect(change.plants[0].plant_id).toMatch(UUID);
    expect(change.actions.length).toBeGreaterThan(0);
    for (const a of change.actions) {
      expect(a.scan_id).toBe(scanId);
      expect(a.registered_by).toBe("owner");
      if (a.plant_id) expect(a.plant_id).toMatch(UUID);
    }
    expect((await repo.listActions()).length).toBe(change.actions.length);
  });

  it("'식물 아님' on an auto item takes the registration back (plant removed) and records it", async () => {
    const { store, repo } = setup();
    const scanId = await repo.startScan(GH, null);
    const auto = store.scans[0].items.find((x) => x.mark === "auto" && x.created_plant)!;
    const before = store.plants.length;
    await repo.applyOwnerAction(scanId, auto.item_id, { kind: "not_plant" });
    expect(store.plants.length).toBe(before - 1);
    expect(store.saves.at(-1)!.deletedPlantIds).toEqual([auto.plant_id]);
    expect(store.actions.some((a) => a.field === "plant" && a.new === null)).toBe(true);
  });

  it("undo puts the greenhouse back exactly as before the scan and keeps the action records", async () => {
    const { store, repo } = setup();
    const first = await repo.startScan(GH, null);
    const afterFirst = structuredClone(store.plants);
    await repo.startScan(GH, null);
    expect(await repo.canUndo(first)).toBe(false); // only the latest scan
    const actionsBefore = store.actions.length;
    await repo.undoScan((await repo.listScans(GH))[0].scan_id);
    const sort = (ps: Plant[]) => [...ps].sort((a, b) => a.plant_id.localeCompare(b.plant_id));
    expect(sort(store.plants)).toEqual(sort(afterFirst));
    expect(store.scans.at(-1)!.undone_at).not.toBeNull();
    expect(store.actions.length).toBe(actionsBefore + 1);
    expect(store.actions.at(-1)).toMatchObject({ field: "scan", new: "undone" });
  });

  it("archive never removes the plant; restore brings it back", async () => {
    const { store, repo } = setup();
    await repo.startScan(GH, null);
    const id = store.plants[0].plant_id;
    const count = store.plants.length;
    await repo.archivePlant(id, "없어졌어요");
    expect(store.plants.length).toBe(count);
    expect((await repo.listPlants(GH)).archived.map((p) => p.plant_id)).toEqual([id]);
    expect(store.saves.at(-1)!.deletedPlantIds).toEqual([]);
    await repo.restorePlant(id);
    expect((await repo.listPlants(GH)).archived).toEqual([]);
  });

  it("'옮겼어요' to another greenhouse checks and bumps both greenhouses", async () => {
    const { store, repo } = setup();
    await repo.startScan(GH, null);
    for (const st of store.scans[0].items) {
      const p = store.plants.find((x) => x.plant_id === st.plant_id && st.created_plant);
      if (p) Object.assign(p, { row: st.row, slot: st.slot }); // old data with slots (before D106)
    }
    const second = await repo.startScan(GH, null);
    const missing = store.scans.at(-1)!.missing[0];
    expect(missing).toBeDefined();
    const v1 = store.versions[GH];
    const v2 = store.versions[GH2];
    await repo.resolveMissing(second, missing.plant_id, { kind: "moved", greenhouseId: GH2 });
    expect(Object.keys(store.saves.at(-1)!.versions).sort()).toEqual([GH, GH2].sort());
    expect(store.versions[GH]).toBe(v1 + 1);
    expect(store.versions[GH2]).toBe(v2 + 1);
    expect(store.plants.find((p) => p.plant_id === missing.plant_id)).toMatchObject({ greenhouse_id: GH2, row: null, slot: null });
  });

  it("another device saved first: the change is recomputed on fresh data and saved once", async () => {
    const { store, repo } = setup();
    await repo.startScan(GH, null);
    const [p, q] = store.plants;
    store.beforeSave = () => {
      store.versions[GH]++; // someone else changed this greenhouse
      store.plants.find((x) => x.plant_id === q.plant_id)!.name = "다른 기기에서 바꾼 이름";
    };
    await repo.updatePlant(p.plant_id, { name: "새 이름" });
    expect(store.plants.find((x) => x.plant_id === p.plant_id)!.name).toBe("새 이름");
    expect(store.plants.find((x) => x.plant_id === q.plant_id)!.name).toBe("다른 기기에서 바꾼 이름"); // not overwritten
  });

  it("a change that changes nothing does not save", async () => {
    const { store, repo } = setup();
    await repo.startScan(GH, null);
    const p = store.plants[0];
    const saves = store.saves.length;
    await repo.updatePlant(p.plant_id, { name: p.name });
    // the first call marks the plant as owner-checked, so it may save; the second cannot change anything.
    const afterFirst = store.saves.length;
    await repo.updatePlant(p.plant_id, { name: p.name });
    expect(store.saves.length).toBe(afterFirst);
    expect(afterFirst - saves).toBeLessThanOrEqual(1);
  });

  it("listeners are told after a change, and creating a greenhouse works", async () => {
    const { repo } = setup();
    let calls = 0;
    const off = repo.subscribe(() => calls++);
    const id = await repo.createGreenhouse({ name: "새 온실", light: "둘 다", rows: 2, slots: 3 });
    expect((await repo.getGreenhouse(id))?.name).toBe("새 온실");
    await repo.startScan(id, null);
    expect(calls).toBe(2);
    off();
  });
});

describe("photos and helpers", () => {
  it("a stored photo is shown through a signed URL; a fixture photo name is left alone", async () => {
    const { repo } = setup();
    const withPhoto = await repo.startScan(GH, photo());
    expect((await repo.getScan(withPhoto))!.scan.photo).toMatch(/^https:\/\/signed\.example\//);
    const { repo: repo2 } = setup();
    const without = await repo2.startScan(GH, null);
    expect((await repo2.getScan(without))!.scan.photo).toBe("photos/shelf_example.jpg");
    expect(isStoredPhoto("11111111-1111-4111-8111-111111111111/a/b.jpg")).toBe(true);
    expect(isStoredPhoto("photos/shelf_example.jpg")).toBe(false);
  });

  it("assignIds leaves known ids alone and diffStates reports nothing for equal states", () => {
    const s = { greenhouses: [], plants: [], scans: [], actions: [] };
    expect(assignIds(s, s, () => "x")).toBe(s);
    expect(diffStates(s, s, {})).toBeNull();
  });

  it("diffStates refuses a change in a greenhouse whose version is unknown", () => {
    const p: Plant = {
      plant_id: "aaaaaaaa-0000-4000-8000-000000000001", greenhouse_id: "unknown", name: "x", crop: null, plant_status: null, cultivar_name: null,
      row: null, slot: null, status: "active", archived_at: null, archived_reason: null, registered_by: "owner", created_by_scan: null,
    };
    const before = { greenhouses: [], plants: [], scans: [], actions: [] };
    expect(() => diffStates(before, { ...before, plants: [p] }, {})).toThrow();
  });

  it("photo is resized to fit the longest side, never enlarged", () => {
    expect(fitInside(4032, 3024, 2048)).toEqual({ width: 2048, height: 1536 });
    expect(fitInside(3024, 4032, 2048)).toEqual({ width: 1536, height: 2048 });
    expect(fitInside(800, 600, 2048)).toEqual({ width: 800, height: 600 });
  });

  it("session cookie detection picks the repository mode", () => {
    const url = "https://abcd1234.supabase.co";
    expect(hasSessionCookie("a=1; sb-abcd1234-auth-token=base64-xyz", url)).toBe(true);
    expect(hasSessionCookie("sb-abcd1234-auth-token.0=part; sb-abcd1234-auth-token.1=part", url)).toBe(true);
    expect(hasSessionCookie("sb-other-auth-token=1", url)).toBe(false);
    expect(hasSessionCookie("sb-abcd1234-auth-token-code-verifier=x", url)).toBe(false);
    expect(hasSessionCookie("", url)).toBe(false);
    expect(hasSessionCookie("sb-abcd1234-auth-token=1", "")).toBe(false);
  });

  it("sends the typed pots in this photo and stores the echoed answer (D99)", async () => {
    const { store, repo } = setup();
    await repo.startScan(GH, null, 4);
    expect(store.analyzeRequests[0].expected_pots).toBe(4);
  });

  it("re-registering a place archives the plants that were there, after the new scan is saved (D117)", async () => {
    const { repo } = setup();
    await scanInto(repo, GH, null, null);
    const before = (await repo.listPlants(GH)).active.map((p) => p.plant_id);
    expect(before.length).toBeGreaterThan(0);
    await scanInto(repo, GH, null, null); // "새 식물만 찍었어요": nothing archived, plants add up
    const added = await repo.listPlants(GH);
    expect(added.active.length).toBe(before.length * 2);
    await scanInto(repo, GH, null, null, added.active.map((p) => p.plant_id)); // "전부 다시 등록할게요"
    const after = await repo.listPlants(GH);
    const old = new Set(added.active.map((p) => p.plant_id));
    expect(after.active.length).toBeGreaterThan(0);
    expect(after.active.some((p) => old.has(p.plant_id))).toBe(false);
    expect(after.archived.map((p) => p.archived_reason)).toEqual(Array(before.length * 2).fill(RESCAN_REASON));
    const failing = { startScan: async () => { throw new Error("no"); }, archivePlant: async () => { throw new Error("must not run"); } };
    await expect(scanInto(failing, GH, null, null, ["x"])).rejects.toThrow("no"); // failed scan changes nothing
    const ctl = new AbortController();
    ctl.abort(); // "취소" before the save: nothing is kept, nothing archived
    const plantsBefore = (await repo.listPlants(GH)).active.length;
    await expect(scanInto(repo, GH, null, null, after.active.map((p) => p.plant_id), false, ctl.signal)).rejects.toThrow();
    expect((await repo.listPlants(GH)).active.length).toBe(plantsBefore);
    const stuck = { startScan: async () => "s1", archivePlant: async (id: string) => { if (id === "b") throw new Error("no"); } };
    expect(await scanInto(stuck, GH, null, null, ["a", "b", "c"])).toEqual({ scanId: "s1", kept: 1 }); // told, not hidden
  });

  it("'새 식물만 더하기' holds every box: nothing registers until the owner checks it", async () => {
    const { repo } = setup();
    await scanInto(repo, GH, null, null);
    const before = (await repo.listPlants(GH)).active.length;
    expect(before).toBeGreaterThan(0);
    const { scanId } = await scanInto(repo, GH, null, null, [], true);
    const data = await repo.listPlants(GH);
    const rec = (await repo.getScan(scanId))!;
    expect(rec.items.length).toBeGreaterThan(0);
    expect(rec.items.every((x) => x.mark === "needs_check" && x.plant_id === null)).toBe(true);
    expect(data.active.length).toBe(before); // no double registration
  });
});

describe("BackendRepository: moving plants (D107)", () => {
  it("moves an active plant and refuses an archived one before calling the store", async () => {
    const store = new MemoryStore();
    store.plants = [
      { plant_id: "p1", greenhouse_id: GH, name: "a", crop: null, plant_status: null, cultivar_name: null, row: 1, slot: 1, status: "active", archived_at: null, archived_reason: null, registered_by: "owner", created_by_scan: null },
      { plant_id: "p2", greenhouse_id: GH, name: "b", crop: null, plant_status: null, cultivar_name: null, row: 1, slot: 2, status: "archived", archived_at: "2026-12-01T00:00:00Z", archived_reason: "없어짐", registered_by: "owner", created_by_scan: null },
    ] as Plant[];
    const repo = new BackendRepository(store);
    expect(await repo.movePlants(["p1"], GH2)).toEqual({ from: [GH] });
    expect(store.plants[0]).toMatchObject({ greenhouse_id: GH2, row: null, slot: null });
    await expect(repo.movePlants(["p2"], GH2)).rejects.toThrow("보관한 식물은 옮길 수 없어요");
  });
});

describe("BackendRepository: shape step (D110)", () => {
  it("asks shapes for the scan's boxes after the finder and keeps them as suggestions only", async () => {
    const store = new MemoryStore();
    const repo = new BackendRepository(store);
    const scanId = await repo.startScan(GH, new Blob(["x"]));
    expect(store.shapeCalls).toHaveLength(1);
    expect(store.shapeCalls[0].photoPath).toContain(`/${GH}/`);
    const rec = (await repo.getScan(scanId))!;
    expect(store.shapeCalls[0].items).toHaveLength(rec.scan.items.filter((it) => it.canopy_box).length);
    const first = rec.scan.items.find((it) => it.item_id === store.shapeCalls[0].items[0].item_id)!;
    expect(first).toMatchObject({ shape_auto: "broad_leaf" });
    expect(rec.scan.shape_status).toBe("ok");
    expect(rec.scan.items.filter((it) => it.shape_top3 && it.shape_auto == null).length).toBeGreaterThan(0);
  });

  it("a failed shape call does not stop the registration", async () => {
    const store = new MemoryStore();
    store.failShapes = true;
    const repo = new BackendRepository(store);
    const rec = (await repo.getScan(await repo.startScan(GH, new Blob(["x"]))))!;
    expect(rec.scan.shape_status).toBe("unreachable");
    expect(rec.scan.items.every((it) => it.shape_auto == null)).toBe(true);
    expect(store.saves).toHaveLength(1);
  });
});
