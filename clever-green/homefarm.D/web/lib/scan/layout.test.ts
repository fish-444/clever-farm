import { describe, expect, it } from "vitest";
import type { Plant } from "./contract";
import { autoLayout, drawnCanopy, placeOrder } from "./layout";

const plant = (id: string, extra: Partial<Plant> = {}) => ({ plant_id: id, row: 9, slot: 9, ...extra }) as Plant;

describe("3D auto layout (D108)", () => {
  it("orders by registration, a moved plant goes to the end", () => {
    const ps = [
      plant("a", { created_at: "2026-12-01T00:00:00Z" }),
      plant("b", { created_at: "2026-12-02T00:00:00Z" }),
      plant("m", { created_at: "2026-11-01T00:00:00Z", placed_at: "2026-12-09T00:00:00Z" }),
    ];
    expect(placeOrder(ps).map((p) => p.plant_id)).toEqual(["a", "b", "m"]);
  });
  it("keeps list order when there are no times (old data, demo)", () => {
    expect(placeOrder([plant("x"), plant("y")]).map((p) => p.plant_id)).toEqual(["x", "y"]);
  });
  it("fills a row left to right and wraps to a second row; old slots are ignored", () => {
    const out = autoLayout([plant("a", { canopy_cm: 30 }), plant("b", { canopy_cm: 30 }), plant("c", { canopy_cm: 30 })], 60, 40);
    expect(out.map((o) => [o.x, o.z])).toEqual([[-15, 5], [15, 5], [-15, -25]]);
    expect(out.map((o) => o.order)).toEqual([1, 2, 3]);
  });
  it("draws a tiny measured plant at least 5 cm, an unmeasured one at the shape default", () => {
    expect(drawnCanopy(plant("t", { canopy_cm: 2 }))).toBe(5);
    expect(drawnCanopy(plant("u"))).toBeUndefined();
  });
});
