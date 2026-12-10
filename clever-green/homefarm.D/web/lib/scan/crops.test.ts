import { describe, expect, it } from "vitest";
import map from "./crop_shape_map.json";
import fixtureJson from "../../../mockup/demo/shelf_scan_fixture.json";
import type { ShelfScanFixture } from "./contract";
import {
  GROUPS,
  SHAPES,
  asChoice,
  chooseCrop,
  cropLabel,
  legacyCropId,
  lookOf,
  matchName,
  suggestions,
  usesAlocasiaProfile,
  type CropGroup,
} from "./crops";
import { initialState, ownerAction, updatePlant, applyScan } from "./logic";

const norm = (s: string) => s.replace(/\s+/g, "").toLowerCase();
const GROUP_KEYS: CropGroup[] = ["foliage", "leafy_veg", "fruit_veg", "succulent", "flower", "other"];

describe("crop_shape_map.json", () => {
  it("has the 6 groups with a colour and one existing default shape each, in that group", () => {
    expect(GROUPS.map((g) => g.key)).toEqual(GROUP_KEYS);
    for (const g of GROUPS) {
      expect(g.color).toMatch(/^#[0-9a-f]{6}$/);
      const d = SHAPES.filter((s) => s.shape_key === g.default_shape);
      expect(d).toHaveLength(1);
      expect(d[0].crop_group).toBe(g.key);
    }
  });

  it("has exactly 20 shapes, each with a label and a known group (6 defaults + 14 exceptions)", () => {
    const keys = SHAPES.map((s) => s.shape_key);
    expect(new Set(keys).size).toBe(20);
    expect(keys).toHaveLength(20);
    for (const s of SHAPES) {
      expect(GROUP_KEYS).toContain(s.crop_group);
      expect(s.label_ko.length).toBeGreaterThan(0);
      expect(Array.isArray(s.names_ko) && Array.isArray(s.names_en)).toBe(true);
      expect(typeof s.autocomplete).toBe("boolean");
    }
  });

  it("has no alias in two entries (spaces and case ignored), and 알로카시아 first for foliage", () => {
    const seen = new Map<string, string>();
    for (const s of SHAPES)
      for (const a of [...s.names_ko, ...s.names_en]) {
        expect(seen.get(norm(a)), `${a} in ${seen.get(norm(a))} and ${s.shape_key}`).toBeUndefined();
        seen.set(norm(a), s.shape_key);
      }
    expect(suggestions("foliage", "")[0]).toBe("알로카시아");
  });

  it("is marked as a draft for the owner", () => {
    expect(map.draft).toMatch(/DRAFT/);
  });
});

describe("chooseCrop", () => {
  it("maps a known name to its shape inside the group, ignoring spaces and case", () => {
    expect(chooseCrop("foliage", " 스킨 답서스 ")).toEqual({ group: "foliage", name: "스킨 답서스", name_source: "list", shape: "vine", shape_source: "auto" });
    expect(chooseCrop("foliage", "Pothos").shape).toBe("vine");
  });

  it.each(GROUPS.map((g) => [g.key, g.default_shape]))("unmapped free text in %s gets the default shape %s", (g, d) => {
    expect(chooseCrop(g as CropGroup, "우리집 이름모를 식물")).toMatchObject({ name_source: "free_text", shape: d, shape_source: "auto" });
  });

  it("matches only inside the chosen group (no fuzzy match)", () => {
    expect(matchName("succulent", "바질")).toBeNull();
    expect(chooseCrop("succulent", "바질")).toMatchObject({ name_source: "free_text", shape: "compact_rosette" });
    expect(matchName("leafy_veg", "바")).toBeNull();
  });

  it("keeps a null name as null", () => {
    expect(chooseCrop("flower", null)).toEqual({ group: "flower", name: null, name_source: null, shape: "orchid_stalk", shape_source: "auto" });
    expect(chooseCrop("flower", "   ").name).toBeNull();
  });

  it("allows a shape override only from the same group", () => {
    expect(chooseCrop("succulent", "알로에", "cactus")).toMatchObject({ shape: "cactus", shape_source: "user" });
    expect(() => chooseCrop("succulent", "알로에", "vine")).toThrow(/not in succulent/);
  });

  it("autocomplete lists only the chosen group's names", () => {
    expect(suggestions("fruit_veg", "토")).toEqual(expect.arrayContaining(["토마토", "방울토마토"]));
    expect(suggestions("fruit_veg", "")).not.toContain("상추");
    expect(suggestions("other", "")).not.toContain("미정");
  });
});

describe("old crop ids and the 3D look", () => {
  it("reads pre-D83 crop ids as in the migration (docs/91 §3)", () => {
    expect(asChoice("alocasia")).toMatchObject({ group: "foliage", name: "알로카시아", name_source: "list", shape: "broad_leaf" });
    expect(asChoice("foliage_other")).toMatchObject({ group: "foliage", name: null, shape: "broad_leaf" });
    expect(asChoice("other")).toBeNull();
    expect(asChoice(null)).toBeNull();
    for (const id of ["alocasia", "foliage_other", "tomato", "lettuce", "succulent", "perilla"]) expect(legacyCropId(asChoice(id))).toBe(id);
  });

  it("not chosen looks like other / unknown_cone in grey; colour is the group's, never a status", () => {
    expect(lookOf(null)).toEqual({ shape: "unknown_cone", color: "#9a9d98", accent: undefined });
    expect(lookOf(chooseCrop("fruit_veg", "딸기"))).toMatchObject({ shape: "low_runner", color: GROUPS[2].color, accent: GROUPS[2].accent });
    expect(cropLabel(null)).toBe("종류 확인 필요");
    expect(cropLabel(chooseCrop("fruit_veg", "딸기"))).toBe("열매채소 · 딸기");
  });

  it("the alocasia watering profile stays with alocasia (and not chosen, as before)", () => {
    expect(usesAlocasiaProfile(chooseCrop("foliage", "Alocasia"))).toBe(true);
    expect(usesAlocasiaProfile(null)).toBe(true);
    expect(usesAlocasiaProfile(chooseCrop("foliage", "몬스테라"))).toBe(false);
    expect(usesAlocasiaProfile(chooseCrop("foliage", null))).toBe(false);
  });
});

describe("plant edits with crop choices", () => {
  const fixture = fixtureJson as unknown as ShelfScanFixture;
  const T = "2026-12-07T01:00:00.000Z";

  it.each(GROUP_KEYS)("a plant can be set to %s and back", (g) => {
    const s0 = initialState(fixture);
    const id = s0.plants[0].plant_id;
    const s = updatePlant(s0, id, { crop: chooseCrop(g, null) }, T);
    expect(s.plants[0].crop).toMatchObject({ group: g, shape: GROUPS.find((x) => x.key === g)!.default_shape });
    expect(s.actions.at(-1)).toMatchObject({ field: "crop", registered_by: "owner" });
  });

  it("a group change resets a picked shape to the new group's mapping", () => {
    const s0 = initialState(fixture);
    const id = s0.plants[0].plant_id;
    let s = updatePlant(s0, id, { crop: chooseCrop("foliage", "알로카시아", "fern") }, T);
    expect(s.plants[0].crop).toMatchObject({ shape: "fern", shape_source: "user" });
    s = updatePlant(s, id, { crop: chooseCrop("succulent", "알로카시아") }, T); // what the picker sends on a group change
    expect(s.plants[0].crop).toMatchObject({ group: "succulent", shape: "compact_rosette", shape_source: "auto", name_source: "free_text" });
  });

  it("the owner sets and clears plant_status, outside and inside a scan", () => {
    const s0 = initialState(fixture);
    const id = s0.plants[0].plant_id;
    let s = updatePlant(s0, id, { plant_status: " 새 잎 나는 중 " }, T);
    expect(s.plants[0].plant_status).toBe("새 잎 나는 중");
    s = updatePlant(s, id, { plant_status: "" }, T);
    expect(s.plants[0].plant_status).toBeNull();
    const { state, scanId } = applyScan(initialState(fixture), "gh-a", fixture.scans[0], T);
    const it0 = state.scans[0].items.find((x) => x.plant_id)!;
    const s2 = ownerAction(state, scanId, it0.item_id, { kind: "status", value: "잎 끝 갈변" }, T);
    expect(s2.plants.find((p) => p.plant_id === it0.plant_id)!.plant_status).toBe("잎 끝 갈변");
    expect(s2.actions.some((a) => a.field === "plant_status" && a.new === "잎 끝 갈변")).toBe(true);
  });

  it("the demo fixture's old crop ids load as choices", () => {
    expect(initialState(fixture).plants.every((p) => p.crop?.group === "foliage" && p.plant_status === null)).toBe(true);
  });
});

describe("shape suggestions (D110)", () => {
  it("a suggested shape brings its own group; [기타] and unknown names give unknown_cone", async () => {
    const { shapeChoice } = await import("./crops");
    expect(shapeChoice("fern")).toMatchObject({ group: "foliage", shape: "fern", name: null });
    expect(shapeChoice("unknown_cone")).toMatchObject({ group: "other", shape: "unknown_cone" });
    expect(shapeChoice("not_a_shape")).toMatchObject({ group: "other", shape: "unknown_cone" });
  });
  it("every shape of the map resolves to itself", async () => {
    const { shapeChoice, SHAPES } = await import("./crops");
    for (const s of SHAPES) expect(shapeChoice(s.shape_key).shape).toBe(s.shape_key);
  });
});
