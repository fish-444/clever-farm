import type { SupabaseClient } from "@supabase/supabase-js";
import { describe, expect, it, vi } from "vitest";
import { FixtureRecords } from "./fixture-records";
import { measurePlantPhoto, measureView, type PlantMeasure } from "./measure";
import { SupabaseRecords } from "./supabase-records";
import type { RecordInput } from "./types";

vi.mock("@/lib/supabase/client", () => ({ createClient: () => null }));
vi.mock("@/lib/scan/prepare-photo", () => ({
  preparePhoto: async () => ({ blob: new Blob(["jpg"]), width: 640, height: 480 }),
}));

const PHOTO = { id: "ph-1", path: "u1/gh/2026-12/ph-1.jpg", plant_id: "p-1", taken_on: "2026-12-07" };
const RESULT: PlantMeasure = {
  schema: "homefarm-c-plant-measure-1",
  plant_id: "p-1",
  photo: PHOTO.path,
  photo_size: { w: 640, h: 480 },
  measured_at: "2026-12-07T00:00:00+00:00",
  engine: {
    name: "phone_analysis",
    model_name: "canopy_detector_v14+leaf_box_detector_v14",
    model_version: "v1+v1",
    canopy: "canopy_detector_v14 v1 (abcdef12)",
    leaf: "leaf_box_detector_v14 v1 (12345678)",
  },
  measured: {
    leaf_count: 3,
    size_class: "중형",
    canopy_cm: 31.5,
    leaf_max_cm: 12,
    colour_box_rgb: [40, 130, 60],
    colour_box_leaves: 3,
    colour_box_of: 3,
    colour_box_via: "box",
  },
  stage_status: "ok",
  limits: ["알로카시아 사진으로만 학습한 모델이에요"],
};

/** Records every write; answers like supabase-js (thenable builders, { error }). */
function fakeSupabase(token: string | null = "tok") {
  const writes: { table: string; op: string; row: Record<string, unknown>; id?: string }[] = [];
  const done = { error: null };
  const supabase = {
    auth: { getSession: async () => ({ data: { session: token ? { access_token: token, user: { id: "u1" } } : null } }) },
    from: (table: string) => ({
      update: (row: Record<string, unknown>) => ({
        eq: (_col: string, id: string) => (writes.push({ table, op: "update", row, id }), Promise.resolve(done)),
      }),
      insert: (row: Record<string, unknown>) => (writes.push({ table, op: "insert", row }), Promise.resolve(done)),
    }),
    storage: { from: () => ({ upload: async () => done, remove: async () => done }) },
  };
  return { supabase: supabase as unknown as SupabaseClient, writes };
}

const answer = (status: number, body: unknown = RESULT) =>
  vi.fn(async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch;

const statuses = (writes: ReturnType<typeof fakeSupabase>["writes"]) =>
  writes.filter((w) => w.table === "photos" && w.op === "update").map((w) => w.row.analysis_status);

describe("per-plant measurement after a plant photo (D79)", () => {
  it("no measure URL: no call, status stays none", async () => {
    const { supabase, writes } = fakeSupabase();
    const fetchFn = answer(200);
    expect(await measurePlantPhoto(supabase, "", PHOTO, fetchFn)).toBe("none");
    expect(fetchFn).not.toHaveBeenCalled();
    expect(writes).toEqual([]);
  });

  it("a photo of no plant is not measured", async () => {
    const { supabase, writes } = fakeSupabase();
    const fetchFn = answer(200);
    expect(await measurePlantPhoto(supabase, "http://c", { ...PHOTO, plant_id: null }, fetchFn)).toBe("none");
    expect(fetchFn).not.toHaveBeenCalled();
    expect(writes).toEqual([]);
  });

  it("200: one observation with the mapped fields, then done", async () => {
    const { supabase, writes } = fakeSupabase();
    const fetchFn = answer(200);
    expect(await measurePlantPhoto(supabase, "http://c/", PHOTO, fetchFn)).toBe("done");
    const [url, init] = (fetchFn as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("http://c/v1/measure");
    expect(init.headers.authorization).toBe("Bearer tok");
    expect(JSON.parse(init.body)).toEqual({ photo_path: PHOTO.path, plant_id: "p-1", crop: null });
    const obs = writes.filter((w) => w.table === "observations");
    expect(obs).toEqual([
      {
        table: "observations",
        op: "insert",
        row: {
          plant_id: "p-1",
          on_date: "2026-12-07",
          src: "analyze",
          engine: "phone_analysis",
          model_name: RESULT.engine.model_name,
          model_version: "v1+v1",
          measured: { ...RESULT.measured, limits: RESULT.limits, stage_status: "ok" },
          photo_id: "ph-1",
        },
      },
    ]);
    expect(statuses(writes)).toEqual(["pending", "done"]);
  });

  it.each([
    ["401", answer(401, { detail: "로그인이 필요해요" })],
    ["503", answer(503, { detail: "분석 모델이 준비되지 않았어요" })],
    ["network error", vi.fn(async () => Promise.reject(new TypeError("fetch failed"))) as unknown as typeof fetch],
  ])("%s: failed, no observation", async (_name, fetchFn) => {
    const { supabase, writes } = fakeSupabase();
    expect(await measurePlantPhoto(supabase, "http://c", PHOTO, fetchFn)).toBe("failed");
    expect(writes.filter((w) => w.table === "observations")).toEqual([]);
    expect(statuses(writes)).toEqual(["pending", "failed"]);
  });

  const photoInput: RecordInput = {
    kind: "photo",
    greenhouse_id: "gh",
    plant_ids: ["p-1"],
    date: "2026-12-07",
    time: null,
    memo: "",
    amount: null,
    unit: null,
    file: new Blob(["x"]),
  };

  it("saving a plant photo does not wait for or depend on the measurement", async () => {
    const { supabase, writes } = fakeSupabase();
    const fetchFn = vi.fn(async () => Promise.reject(new TypeError("down"))) as unknown as typeof fetch;
    const repo = new SupabaseRecords(supabase, () => new Date("2026-12-07T09:00:00"), "http://c", fetchFn);
    await repo.save(photoInput); // resolves even though the server is down
    expect(writes.find((w) => w.table === "photos" && w.op === "insert")?.row).toMatchObject({ kind: "plant", plant_id: "p-1" });
    expect(await repo.measuring).toBe("failed");
    expect(writes.filter((w) => w.table === "observations")).toEqual([]);
  });

  it("saving with a measure URL writes the observation for that photo", async () => {
    const { supabase, writes } = fakeSupabase();
    const repo = new SupabaseRecords(supabase, () => new Date("2026-12-07T09:00:00"), "http://c", answer(200));
    await repo.save(photoInput);
    expect(await repo.measuring).toBe("done");
    const photoId = writes.find((w) => w.table === "photos" && w.op === "insert")?.row.id;
    expect(writes.find((w) => w.table === "observations")?.row).toMatchObject({ photo_id: photoId, plant_id: "p-1" });
  });

  it("the demo (fixture) repository never calls the measure server", async () => {
    const spy = vi.spyOn(globalThis, "fetch");
    const repo = new FixtureRecords(null, async () => [], () => new Date("2026-12-07T09:00:00"), async () => "data:image/jpeg;base64,xx");
    await repo.save({ ...photoInput, greenhouse_id: "gh-a", plant_ids: [] });
    expect(spy).not.toHaveBeenCalled();
    spy.mockRestore();
  });

  it("shows the values as the C plant card does: canopy cm first, leaf count, rounded colour", () => {
    expect(measureView(RESULT.measured)).toEqual({ size: "중형", found: true, text: "포기 31.5cm · 잎 3장", colour: [40, 130, 60], stage: null });
    expect(measureView({ ...RESULT.measured, canopy_cm: null, colour_box_rgb: [40.4, 129.6, 60] }).text).toBe("잎 12cm · 잎 3장");
    expect(measureView({ ...RESULT.measured, canopy_cm: null, colour_box_rgb: [40.4, 129.6, 60] }).colour).toEqual([40, 130, 60]);
  });

  it("nothing found (미검출 or 0 leaves) says so instead of empty values", () => {
    const none = { ...RESULT.measured, leaf_count: 0, size_class: "미검출", canopy_cm: null, leaf_max_cm: null, colour_box_rgb: null };
    expect(measureView(none)).toMatchObject({ size: "미검출", found: false, colour: null });
    expect(measureView(none).text).toContain("잎이 잡히지 않았어요");
    expect(measureView(null).found).toBe(false);
  });

  it("a missing leaf stage gets a short notice; the other values stay (R1 WP3)", () => {
    expect(measureView({ ...RESULT.measured, stage_status: "off" })).toMatchObject({ found: true, text: "포기 31.5cm · 잎 3장", stage: "잎 단계는 꺼 둠" });
    expect(measureView({ ...RESULT.measured, stage_status: "no_key" }).stage).toBe("잎 단계는 연결 안 됨");
    expect(measureView({ ...RESULT.measured, stage_status: "network_error" }).stage).toBe("잎 단계는 연결 안 됨");
    expect(measureView({ ...RESULT.measured, stage_status: "model_missing" }).stage).toBe("잎 단계는 연결 안 됨");
    expect(measureView({ ...RESULT.measured, stage_status: "ok" }).stage).toBeNull();
    expect(measureView(RESULT.measured).stage).toBeNull(); // records saved before R1 have no stage_status
  });
});
