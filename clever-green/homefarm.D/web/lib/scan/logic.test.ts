import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import fixtureJson from "../../../mockup/demo/shelf_scan_fixture.json";
import type { Plant, ShelfScanFixture } from "./contract";
import { chooseCrop, cropLabel } from "./crops";

const TOMATO = chooseCrop("fruit_veg", "토마토");
const ALOCASIA = chooseCrop("foliage", "알로카시아");
import { FixtureRepository } from "./fixture-repository";
import {
  applyScan,
  autoName,
  canUndo,
  countFields,
  countNote,
  initialState,
  itemReason,
  movePlantsTo,
  ownerAction,
  parsePots,
  resolveMissing,
  restorePlant,
  summarize,
  undoScan,
  type DemoState,
} from "./logic";

const fixture = fixtureJson as unknown as ShelfScanFixture;
const T0 = "2026-12-04T01:00:00.000Z";
const T1 = "2026-12-04T02:00:00.000Z";
const GH = "gh-a";

const plant = (s: DemoState, id: string) => s.plants.find((p) => p.plant_id === id);
const byId = (ps: Plant[]) => [...ps].sort((a, b) => a.plant_id.localeCompare(b.plant_id));

/** Old data (before D106): plants made by a scan kept the item's row/slot. The slot tests below start from that. */
function withOldSlots(r: ReturnType<typeof applyScan>) {
  for (const st of r.state.scans.find((x) => x.scan_id === r.scanId)!.items) {
    const p = r.state.plants.find((x) => x.plant_id === st.plant_id && st.created_plant);
    if (p) Object.assign(p, { row: st.row, slot: st.slot });
  }
  return r;
}

function scan1() {
  return withOldSlots(applyScan(initialState(fixture), GH, fixture.scans[0], T0));
}

describe("places flow (D106)", () => {
  it("a scan registers new plants in the place with no slot", () => {
    const { state } = applyScan(initialState(fixture), GH, fixture.scans[0], T0);
    const made = state.plants.filter((p) => p.created_by_scan);
    expect(made.length).toBeGreaterThan(0);
    expect(made.every((p) => p.greenhouse_id === GH && p.row === null && p.slot === null)).toBe(true);
  });
});

describe("linking keeps an old plant's slot when the scan has none (D106)", () => {
  it("does not write null over the stored slot", () => {
    const s0 = initialState(fixture);
    const noGrid = structuredClone(fixture.scans[0]);
    for (const it of noGrid.items) Object.assign(it, { row: null, slot: null });
    const { state, scanId } = applyScan(s0, GH, noGrid, T0);
    const s = ownerAction(state, scanId, noGrid.items[0].item_id, { kind: "link", plantId: "p1" }, T1);
    expect(plant(s, "p1")?.row).toBe(plant(s0, "p1")?.row);
    expect(plant(s, "p1")?.slot).toBe(plant(s0, "p1")?.slot);
  });
});

describe("scan apply and summary", () => {
  it("counts auto / needs_check / missing from scan 1", () => {
    const { state, scanId } = scan1();
    const rec = state.scans.find((r) => r.scan_id === scanId)!;
    expect(summarize(rec)).toMatchObject({ auto: 5, needs_check: 3, confirmed: 0, excluded: 0, missing: 0 });
    // auto new plants are registered with auto names after the two seed plants
    expect(plant(state, "pl-scan-001-2")?.name).toBe("알로카시아 3");
    expect(plant(state, "pl-scan-001-2")?.registered_by).toBe("auto");
    // needs_check items are not registered yet
    expect(plant(state, "pl-scan-001-6")).toBeUndefined();
    expect(state.actions).toHaveLength(0);
  });

  it("crop 'other' is always needs_check, even if C said auto", () => {
    const scan = structuredClone(fixture.scans[0]);
    scan.items[5].registration_status = "auto";
    const { state, scanId } = applyScan(initialState(fixture), GH, scan, T0);
    const st = state.scans.find((r) => r.scan_id === scanId)!.items[5];
    expect(st.mark).toBe("needs_check");
    expect(itemReason(state.plants, scan.items[5], st).text).toContain("어떤 작물인지");
  });
});

// The real engine today (no crop classifier): every item is crop_type "other" with no crop score.
function engineLike(scan: (typeof fixture.scans)[number]) {
  const s = structuredClone(scan);
  for (const it of s.items) {
    it.crop_type = "other";
    it.crop_prob = null;
    it.confidence_parts.crop = null;
  }
  return s;
}

describe("no crop classifier (crop_type other, crop_prob null)", () => {
  it("asks 종류 확인 필요 for every new plant and registers none of them", () => {
    const scan = engineLike(fixture.scans[0]);
    const before = initialState(fixture);
    const { state, scanId } = applyScan(before, GH, scan, T0);
    const rec = state.scans.find((r) => r.scan_id === scanId)!;
    const fresh = rec.items.filter((st) => st.is_new);
    expect(fresh.length).toBeGreaterThan(0);
    for (const st of fresh) {
      const it = scan.items.find((x) => x.item_id === st.item_id)!;
      expect(st).toMatchObject({ mark: "needs_check", crop: null, plant_id: null });
      expect(itemReason(state.plants, it, st).text).toContain("어떤 작물인지");
    }
    expect(state.plants).toHaveLength(before.plants.length);
  });

  it("keeps the crop of plants that are already registered and does not ask for it again", () => {
    const a = scan1();
    const scan = engineLike(fixture.scans[1]);
    const { state, scanId } = applyScan(a.state, GH, scan, T1);
    const rec = state.scans.find((r) => r.scan_id === scanId)!;
    const known = rec.items.filter((st) => !st.is_new && st.plant_id);
    expect(known.length).toBeGreaterThan(0);
    for (const st of known) {
      const was = plant(a.state, st.plant_id!)!;
      expect(st.crop).toEqual(was.crop);
      expect(plant(state, st.plant_id!)!.crop).toEqual(was.crop);
    }
    // same_plant + auto stays auto: the crop question is not asked again
    const stOf = (id: string) => rec.items.find((x) => x.item_id === id)!;
    const autos = scan.items.filter((it) => it.match === "same_plant" && it.registration_status === "auto" && !stOf(it.item_id).is_new);
    expect(autos.length).toBeGreaterThan(0);
    for (const it of autos) expect(stOf(it.item_id).mark).toBe("auto");
    // and a needs_check reason never blames the crop when there is no crop score
    for (const it of scan.items) {
      const st = rec.items.find((x) => x.item_id === it.item_id)!;
      if (st.crop != null) expect(itemReason(state.plants, it, st).text).not.toContain("작물이 확실하지");
    }
  });

  it("a missing crop score is skipped when picking the weakest part", () => {
    const { state, scanId } = scan1();
    const it = structuredClone(fixture.scans[0].items[0]);
    const st = state.scans.find((r) => r.scan_id === scanId)!.items[0];
    Object.assign(it, { association: "matched", slot_reason: null, match: "same_plant" });
    it.confidence_parts = { detector: 0.9, association: 0.9, slot: 0.9, crop: null, match: 0.4 };
    expect(itemReason(state.plants, it, st).text).toContain("같은지");
  });

  it("picking only a group (관엽식물, no name) saves it and names the plant after the group", () => {
    const { state, scanId } = applyScan(initialState(fixture), GH, engineLike(fixture.scans[0]), T0);
    const id = state.scans[0].items.find((st) => st.is_new)!.item_id;
    const foliage = chooseCrop("foliage", null);
    const s = ownerAction(state, scanId, id, { kind: "crop", crop: foliage }, T1);
    const st = s.scans[0].items.find((x) => x.item_id === id)!;
    expect(st.crop).toEqual(foliage);
    expect(plant(s, st.plant_id!)).toMatchObject({ crop: { group: "foliage", shape: "broad_leaf" }, name: "관엽식물 1", registered_by: "owner" });
    expect(cropLabel(foliage)).toBe("관엽식물");
  });
});

describe("owner actions", () => {
  it("confirm links an ambiguous item to its candidate and records old/new mark", () => {
    const { state, scanId } = scan1();
    const s = ownerAction(state, scanId, "5", { kind: "confirm" }, T1);
    const st = s.scans[0].items.find((x) => x.item_id === "5")!;
    expect(st).toMatchObject({ mark: "confirmed", plant_id: "p2", created_plant: false });
    expect(s.actions.at(-1)).toMatchObject({ field: "mark", old: "needs_check", new: "confirmed", registered_by: "owner", item_id: "5" });
  });

  it("crop choice registers an 'other' item with that crop", () => {
    const { state, scanId } = scan1();
    const s = ownerAction(state, scanId, "6", { kind: "crop", crop: TOMATO }, T1);
    expect(plant(s, "pl-scan-001-6")).toMatchObject({ crop: TOMATO, name: "토마토 1", registered_by: "owner", plant_status: null });
    expect(s.actions.some((a) => a.field === "crop" && a.old === null && a.new === TOMATO)).toBe(true);
  });

  it("not_plant takes back the plant this item created and marks the item excluded", () => {
    const { state, scanId } = scan1();
    const s = ownerAction(state, scanId, "2", { kind: "not_plant" }, T1);
    expect(plant(s, "pl-scan-001-2")).toBeUndefined();
    expect(s.scans[0].items[1].mark).toBe("excluded");
    expect(s.actions.find((a) => a.field === "plant")).toMatchObject({ old: "알로카시아 3", new: null });
  });

  it("place change onto an occupied place swaps the two plants", () => {
    const { state, scanId } = scan1();
    const s = ownerAction(state, scanId, "3", { kind: "place", row: 3, slot: 1 }, T1);
    expect(plant(s, "pl-scan-001-3")).toMatchObject({ row: 3, slot: 1 });
    expect(plant(s, "p1")).toMatchObject({ row: 2, slot: 3 });
    expect(s.scans[0].items[0]).toMatchObject({ row: 2, slot: 3 }); // item of p1 follows
    expect(s.actions.filter((a) => a.field === "place").map((a) => [a.old, a.new])).toEqual([
      ["3-1", "2-3"],
      ["2-3", "3-1"],
    ]);
  });

  it("name, cultivar and link are recorded and change only their field", () => {
    const { state, scanId } = scan1();
    let s = ownerAction(state, scanId, "4", { kind: "name", name: "큰 잎" }, T1);
    s = ownerAction(s, scanId, "4", { kind: "cultivar", value: "Frydek" }, T1);
    expect(plant(s, "pl-scan-001-4")).toMatchObject({ name: "큰 잎", cultivar_name: "Frydek", crop: ALOCASIA });
    s = ownerAction(s, scanId, "8", { kind: "link", plantId: "p2" }, T1);
    expect(plant(s, "pl-scan-001-8")).toBeUndefined();
    expect(plant(s, "p2")).toMatchObject({ row: 2, slot: 1, name: "알로카시아 2" });
    expect(s.scans[0].items[7]).toMatchObject({ mark: "edited", plant_id: "p2", moved_from: { row: 3, slot: 5 } });
    expect(s.actions.map((a) => a.field)).toEqual(
      expect.arrayContaining(["name", "cultivar_name", "linked_item", "plant", "mark"]),
    );
  });
});

describe("undo", () => {
  it("restores the greenhouse exactly as before the scan and keeps the records", () => {
    const before = initialState(fixture);
    const { state, scanId } = applyScan(before, GH, fixture.scans[0], T0);
    let s = ownerAction(state, scanId, "3", { kind: "place", row: 3, slot: 1 }, T1);
    s = ownerAction(s, scanId, "6", { kind: "crop", crop: chooseCrop("leafy_veg", "상추") }, T1);
    const n = s.actions.length;
    s = undoScan(s, scanId, T1);
    expect(byId(s.plants)).toEqual(byId(before.plants));
    expect(s.actions.length).toBe(n + 1);
    expect(s.scans[0].undone_at).toBe(T1);
  });

  it("leaves plants moved in or out after the scan alone (D129)", () => {
    const before = initialState(fixture);
    const { state, scanId } = applyScan(before, GH, fixture.scans[0], T0);
    const made = state.plants.filter((p) => p.created_by_scan === scanId).map((p) => p.plant_id);
    const visitor = { ...structuredClone(plant(state, "p1")!), plant_id: "v1", greenhouse_id: "gh-c", created_by_scan: null };
    let s: DemoState = { ...state, plants: [...state.plants, visitor] };
    s = movePlantsTo(s, ["v1"], GH, T1).state; // moved in after the scan
    s = movePlantsTo(s, ["p2"], "gh-c", T1).state; // an old plant moved out
    s = movePlantsTo(s, [made[0]], "gh-c", T1).state; // a plant the scan made, moved out
    s = undoScan(s, scanId, T1);
    expect(plant(s, "v1")?.greenhouse_id).toBe(GH);
    expect(plant(s, "p2")?.greenhouse_id).toBe("gh-c");
    expect(plant(s, made[0])?.greenhouse_id).toBe("gh-c");
    expect(made.slice(1).some((id) => plant(s, id))).toBe(false);
    expect(plant(s, "p1")).toEqual(plant(before, "p1"));
  });

  it("is allowed only on the latest scan and only within the window", () => {
    const a = scan1();
    const b = applyScan(a.state, GH, fixture.scans[1], T1);
    expect(canUndo(b.state, a.scanId, Date.parse(T1))).toBe(false);
    expect(canUndo(b.state, b.scanId, Date.parse(T1))).toBe(true);
    expect(canUndo(b.state, b.scanId, Date.parse(T1) + 25 * 3_600_000)).toBe(false);
  });
});

describe("re-scan", () => {
  it("applies moved, new and missing", () => {
    const a = scan1();
    const { state, scanId } = applyScan(a.state, GH, fixture.scans[1], T1);
    const rec = state.scans.find((r) => r.scan_id === scanId)!;
    expect(rec.items[0]).toMatchObject({ plant_id: "p1", moved_from: { row: 3, slot: 1 }, row: 3, slot: 2 });
    expect(plant(state, "p1")).toMatchObject({ row: 3, slot: 2 });
    expect(rec.items[6]).toMatchObject({ is_new: true, mark: "auto" });
    expect(plant(state, rec.items[6].plant_id!)?.name).toBe("알로카시아 7");
    expect(rec.missing).toEqual([{ plant_id: "pl-scan-001-8", choice: "pending" }]);
    expect(rec.items[2].mark).toBe("needs_check"); // slot_reason "두 줄 사이"
    // item 6 was never registered in scan 1, so it comes back as new + crop "other" -> needs_check
    expect(summarize(rec)).toMatchObject({ auto: 5, needs_check: 2, missing: 1 });
  });

  it("archive never removes records and restore brings the plant back", () => {
    const a = scan1();
    const b = applyScan(a.state, GH, fixture.scans[1], T1);
    let s = resolveMissing(b.state, b.scanId, "pl-scan-001-8", { kind: "gone" }, T1);
    const p = plant(s, "pl-scan-001-8")!;
    expect(p).toMatchObject({ status: "archived", archived_at: T1, archived_reason: "없어졌어요" });
    expect(s.plants.length).toBe(b.state.plants.length);
    expect(s.actions.find((x) => x.field === "status")).toMatchObject({ old: "active", new: "archived" });
    s = restorePlant(s, "pl-scan-001-8", T1);
    expect(plant(s, "pl-scan-001-8")).toMatchObject({ status: "active", archived_at: null, row: 2, slot: 1 });
  });

  it("moved to an undecided place keeps the plant with no place", () => {
    const a = scan1();
    const b = applyScan(a.state, GH, fixture.scans[1], T1);
    const s = resolveMissing(b.state, b.scanId, "pl-scan-001-8", { kind: "moved", greenhouseId: null }, T1);
    expect(plant(s, "pl-scan-001-8")).toMatchObject({ status: "active", greenhouse_id: GH, row: null, slot: null });
  });
});

describe("auto names", () => {
  it("picks the next free number and skips numbers of archived plants", () => {
    const base = initialState(fixture).plants;
    const archived = { ...base[0], plant_id: "x", name: "알로카시아 3", status: "archived" as const };
    expect(autoName(base, GH, ALOCASIA)).toBe("알로카시아 3");
    expect(autoName([...base, archived], GH, ALOCASIA)).toBe("알로카시아 4");
    expect(autoName(base, GH, TOMATO)).toBe("토마토 1");
    expect(autoName(base, "gh-c", ALOCASIA)).toBe("알로카시아 1");
    expect(autoName(base, GH, chooseCrop("succulent", null))).toBe("다육·선인장 1");
  });
});

describe("no auto-accept threshold in code", () => {
  it("never compares confidence or crop_prob with a number literal", () => {
    const root = join(__dirname, "..", "..");
    const files: string[] = [];
    const walk = (d: string) => {
      for (const f of readdirSync(d)) {
        if (f === "node_modules" || f.startsWith(".")) continue;
        const p = join(d, f);
        if (statSync(p).isDirectory()) walk(p);
        else if (/\.(ts|tsx)$/.test(f) && !f.endsWith(".test.ts")) files.push(p);
      }
    };
    ["lib", "components", "app"].forEach((d) => walk(join(root, d)));
    const bad = /(confidence\w*|crop_prob)\s*[<>]=?\s*[\d.]+|[\d.]+\s*[<>]=?\s*[\w.]*(confidence|crop_prob)/;
    expect(files.length).toBeGreaterThan(5);
    expect(files.filter((f) => bad.test(readFileSync(f, "utf8")))).toEqual([]);
  });
});

describe("FixtureRepository", () => {
  it("gives the n-th fixture scan to the n-th scan and keeps state in storage", async () => {
    const mem = new Map<string, string>();
    const storage = { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => mem.set(k, v) } as unknown as Storage;
    const r = new FixtureRepository(async () => fixture, storage, () => new Date(T0));
    const first = await r.startScan(GH, null);
    const second = await r.startScan(GH, null);
    expect([first, second]).toEqual(["scan-001", "scan-002"]);
    await r.undoScan(second);
    expect(await r.startScan(GH, null)).toBe("scan-002-2");
    const again = new FixtureRepository(async () => fixture, storage);
    expect((await again.listScans(GH)).map((x) => x.scan_id)).toEqual(["scan-002-2", "scan-002", "scan-001"]);
  });
});

describe("typed pots in this photo (D99, U1 flag only)", () => {
  it("accepts a whole number 1-99 and treats anything else as not valid", () => {
    expect(["1", " 7 ", "99"].map(parsePots)).toEqual([1, 7, 99]);
    expect(["", "0", "100", "3.5", "-2", "abc", "1e1"].map(parsePots)).toEqual([null, null, null, null, null, null, null]);
  });

  it("has the server's four statuses", () => {
    expect(countFields(null, [1, 2])).toEqual({ expected_pots: null, found_count: 2, count_status: "not_given" });
    expect(countFields(2, [1, 2]).count_status).toBe("match");
    expect(countFields(3, [1, 2]).count_status).toBe("fewer");
    expect(countFields(1, [1, 2]).count_status).toBe("more");
  });

  it("says one line only when the count differs", () => {
    const scan = fixture.scans[0];
    expect(countNote(scan)).toBeNull(); // older scans have no count fields
    expect(countNote({ ...scan, ...countFields(null, [1]) })).toBeNull();
    expect(countNote({ ...scan, ...countFields(1, [1]) })).toBeNull();
    expect(countNote({ ...scan, ...countFields(5, [1, 2, 3]) })).toBe("화분 5개 중 3개를 찾았어요. 빠진 화분을 눌러 알려 주세요");
    expect(countNote({ ...scan, ...countFields(2, [1, 2, 3]) })).toBe("화분이 2개라고 하셨는데 3개를 찾았어요. 아닌 것을 지워 주세요");
  });

  it("demo: keeps the typed number with the scan and leaves the items as they were", async () => {
    const r = new FixtureRepository(async () => fixture, null, () => new Date(T0));
    const id = await r.startScan(GH, null, 99);
    const rec = (await r.getScan(id))!;
    expect(rec.scan.expected_pots).toBe(99);
    expect(rec.scan.count_status).toBe("fewer");
    // the demo adds made-up shape suggestions (D110); everything else is the fixture's
    expect(rec.scan.items.map(({ shape_top3, shape_auto, ...it }) => (void shape_top3, void shape_auto, it))).toEqual(fixture.scans[0].items);
    const plain = await new FixtureRepository(async () => fixture, null, () => new Date(T0)).startScan(GH, null);
    expect(plain).toBe("scan-001");
  });

  it("scan form: optional number field with a number keypad, sent with the scan", () => {
    const src = readFileSync(join(__dirname, "../../components/scan/scan-new.tsx"), "utf8");
    expect(src).toContain("사진 속 화분 수");
    expect(src).toMatch(/inputMode="numeric"/);
    expect(src).toContain("await scanInto(getRepository(), greenhouseId, photo, parsePots(pots), old, rescan && again === \"add\", ctl.signal)");
    const result = readFileSync(join(__dirname, "../../components/scan/scan-result.tsx"), "utf8");
    expect(result).toContain("countNote(rec.scan)");
  });
});
