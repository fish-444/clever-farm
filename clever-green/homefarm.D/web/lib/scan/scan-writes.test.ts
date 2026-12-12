// R1 WP2 (2026-12-08): the shelf scan (W-S) is registration only. A scan and a re-scan, through the real
// SupabaseStore against a recording fake of supabase-js, must write no `observations` row and no measured value
// into a plant. Two places where measured values ride along today are pinned below and reported, not removed.
import { afterEach, describe, expect, it, vi } from "vitest";
import fixtureJson from "../../../mockup/demo/shelf_scan_fixture.json";
import { BackendRepository } from "./backend-repository";
import type { ShelfScanFixture } from "./contract";
import { SupabaseStore } from "./supabase-store";

vi.mock("@/lib/supabase/client", () => ({ createClient: () => null }));
vi.mock("./prepare-photo", () => ({ preparePhoto: async () => ({ blob: new Blob(["jpg"]), width: 640, height: 480 }) }));

const fixture = fixtureJson as unknown as ShelfScanFixture;
const GH = "00000000-0000-4000-8000-0000000000a1";
const USER = "11111111-1111-4111-8111-111111111111";
/** Fields that are measurements (W-P values). None may be written by the shelf scan into a plant. */
const MEASURED = ["leaf_count", "canopy_cm", "leaf_max_cm", "size_class", "measured", "colour_box_rgb", "colour_box_leaves",
  "colour_box_of", "colour_box_via"];

type Write = { target: string; op: string; payload: unknown };

/** supabase-js stand-in: thenable query builders over in-memory rows; every write is recorded. */
function fakeSupabase() {
  const writes: Write[] = [];
  const db: Record<string, Record<string, unknown>[]> = {
    workbenches: [{ id: GH, name: "선반", grid_rows: 3, grid_slots: 5, width_cm: null, depth_cm: null, light_type: "인공광", scan_version: 0 }],
    plants: [],
    scans: [],
    observations: [],
  };
  const builder = (table: string) => {
    let rows = () => db[table] ?? [];
    const b = {
      select: () => b,
      order: () => b,
      range: (from: number, to: number) => ((rows = ((prev) => () => prev().slice(from, to + 1))(rows)), b),
      is: () => b,
      eq: (col: string, val: unknown) => ((rows = ((prev) => () => prev().filter((r) => col in r ? r[col] === val : true))(rows)), b),
      single: () => b,
      insert: (payload: unknown) => (writes.push({ target: table, op: "insert", payload }), b),
      update: (payload: unknown) => (writes.push({ target: table, op: "update", payload }), b),
      upsert: (payload: unknown) => (writes.push({ target: table, op: "upsert", payload }), b),
      delete: () => (writes.push({ target: table, op: "delete", payload: null }), b),
      then: (ok: (v: unknown) => unknown) => ok({ data: structuredClone(rows()), error: null }),
    };
    return b;
  };
  const client = {
    auth: { getSession: async () => ({ data: { session: { user: { id: USER }, access_token: "tok" } } }) },
    from: builder,
    storage: {
      from: (bucket: string) => ({
        upload: async (path: string) => (writes.push({ target: `storage:${bucket}`, op: "upload", payload: path }), { error: null }),
        remove: async () => ({ error: null }),
      }),
    },
    rpc: async (name: string, args: Record<string, unknown>) => {
      writes.push({ target: `rpc:${name}`, op: "call", payload: structuredClone(args) });
      const scans = args.p_scans as Record<string, unknown>[];
      for (const s of scans) db.scans = db.scans.filter((x) => x.id !== s.id).concat({ ...s });
      const plants = args.p_plants as Record<string, unknown>[];
      for (const p of plants) db.plants = db.plants.filter((x) => x.id !== p.id).concat({ ...p, deleted_at: null });
      db.workbenches[0].scan_version = (db.workbenches[0].scan_version as number) + 1;
      return { error: null };
    },
  };
  return { client, writes, db };
}

/** The real engine adds leaf_count per item (D68); the fake answer does too. */
function answer(index: number) {
  const fx = structuredClone(fixture.scans[Math.min(index, fixture.scans.length - 1)]);
  for (const it of fx.items) (it as unknown as Record<string, unknown>).leaf_count = 4;
  return fx;
}

afterEach(() => vi.unstubAllGlobals());

describe("shelf scan writes registration only (R1 WP2)", () => {
  it("a scan and a re-scan write no observations row and no measured value into a plant", async () => {
    const { client, writes, db } = fakeSupabase();
    let calls = 0;
    const shapes = { shape_model: "shape_probe_v2", shape_status: "ok", items: [] }; // shape step (D110): its own call, writes nothing
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => new Response(JSON.stringify(String(url).endsWith("/shapes") ? shapes : answer(calls++)), { status: 200 })),
    );
    vi.stubGlobal("crypto", { ...globalThis.crypto, randomUUID: () => `bbbbbbbb-0000-4000-8000-${String(writes.length).padStart(12, "0")}` });
    const store = new SupabaseStore(client as never, "http://d");
    const repo = new BackendRepository(store, () => new Date("2026-12-08T03:00:00.000Z"));

    await repo.startScan(GH, new Blob(["x"], { type: "image/jpeg" }));
    // a W-P measurement exists for one plant before the re-scan (it feeds the 3D size only)
    db.observations.push({ plant_id: db.plants[0].id, src: "analyze", measured: { canopy_cm: 31.5, leaf_count: 6 } });
    await repo.startScan(GH, new Blob(["y"], { type: "image/jpeg" }));

    expect(calls).toBe(2);
    // where the scan writes: the photo file, its photos row, and save_shelf_state (scans, plants, corrections)
    expect(new Set(writes.map((w) => w.target))).toEqual(new Set(["storage:photos", "photos", "rpc:save_shelf_state"]));
    expect(writes.some((w) => w.target === "observations")).toBe(false);
    for (const w of writes.filter((x) => x.target === "photos")) expect(Object.keys(w.payload as object)).not.toContain("measured");

    const saves = writes.filter((w) => w.target === "rpc:save_shelf_state").map((w) => w.payload as Record<string, Record<string, unknown>[]>);
    expect(saves.length).toBeGreaterThanOrEqual(2);
    for (const s of saves) {
      for (const p of s.p_plants) for (const k of MEASURED) expect(p, `plant row has ${k}`).not.toHaveProperty(k);
      for (const a of s.p_actions) expect(MEASURED).not.toContain(a.field);
    }

    // Reported, not removed (R1 WP2 §3): measured values that ride along inside the stored scan.
    // (1) scans.result is the engine answer as received: each item keeps its leaf_count (api/scan_engine.py).
    const scanRows = saves.flatMap((s) => s.p_scans);
    expect(scanRows.some((r) => ((r.result as { items: Record<string, unknown>[] }).items ?? []).some((it) => it.leaf_count === 4))).toBe(true);
    // (2) scans.snapshot is a copy of the plants before the scan (for undo); the in-memory plant carries the
    //     latest W-P canopy_cm (supabase-store.ts load), so the second scan's snapshot holds it.
    const second = scanRows[scanRows.length - 1];
    expect((second.snapshot as Record<string, unknown>[]).some((p) => p.canopy_cm === 31.5)).toBe(true);
  });
});
