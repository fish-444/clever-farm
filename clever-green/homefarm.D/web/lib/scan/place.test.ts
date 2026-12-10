import { describe, expect, it } from "vitest";
import shelfFixture from "../../../mockup/demo/shelf_scan_fixture.json";
import type { Greenhouse, ShelfScanFixture } from "./contract";
import { FixtureRepository } from "./fixture-repository";
import { checkPlace, PlaceError } from "./place";

const g = (id: string, name: string, archived_at: string | null = null): Greenhouse => ({
  id, name, rows: 3, slots: 5, width_cm: null, depth_cm: null, light: "인공광", kind: "shelf", archived_at,
});

describe("checkPlace (D102)", () => {
  const places = [g("a", "선반 A"), g("b", "창가"), g("c", "베란다", "2026-12-01T00:00:00Z")];

  it("refuses an empty name and a name already used, ignoring case and spaces", () => {
    expect(() => checkPlace(places, null, { name: "  " })).toThrow(PlaceError);
    expect(() => checkPlace(places, null, { name: "선반a" })).toThrow("같은 이름의 장소가 있어요.");
    expect(() => checkPlace(places, "b", { name: " 선반 A " })).toThrow(PlaceError);
  });

  it("allows the place's own name, and the name of an archived place", () => {
    expect(() => checkPlace(places, "a", { name: "선반 A" })).not.toThrow();
    expect(() => checkPlace(places, null, { name: "베란다" })).not.toThrow();
  });

  it("blocks archiving while plants are in the place, and says how many", () => {
    expect(() => checkPlace(places, "a", { archived: true }, 2)).toThrow("식물 2개가 있어서");
    expect(() => checkPlace(places, "a", { archived: true }, 0)).not.toThrow();
  });
});

describe("FixtureRepository places", () => {
  it("creates, renames, changes kind and archives an empty place", async () => {
    const repo = new FixtureRepository(async () => shelfFixture as unknown as ShelfScanFixture, null, () => new Date("2026-12-09T00:00:00Z"));
    const id = await repo.createGreenhouse({ name: "창가", kind: "window", light: "창가", rows: 3, slots: 5 });
    await expect(repo.createGreenhouse({ name: " 창 가", light: "창가", rows: 3, slots: 5 })).rejects.toThrow(PlaceError);
    await repo.updateGreenhouse(id, { name: "남쪽 창가", kind: "shelf" });
    expect(await repo.getGreenhouse(id)).toMatchObject({ name: "남쪽 창가", kind: "shelf", archived_at: null });
    await repo.updateGreenhouse(id, { archived: true });
    expect((await repo.getGreenhouse(id))?.archived_at).toBe("2026-12-09T00:00:00.000Z");
  });

  it("refuses to archive a place that still has plants", async () => {
    const repo = new FixtureRepository(async () => shelfFixture as unknown as ShelfScanFixture, null, () => new Date("2026-12-09T00:00:00Z"));
    const [first] = await repo.listGreenhouses();
    const n = (await repo.listPlants(first.id)).active.length;
    expect(n).toBeGreaterThan(0);
    await expect(repo.updateGreenhouse(first.id, { archived: true })).rejects.toThrow(`식물 ${n}개가 있어서`);
  });
});
