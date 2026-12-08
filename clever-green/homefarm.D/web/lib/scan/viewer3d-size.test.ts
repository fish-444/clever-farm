// D84/D85: the 3D viewer draws a plant at least MIN_DRAW_CM wide; the measured value and the label stay as they are.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { runInNewContext } from "node:vm";
import { describe, expect, it } from "vitest";

type V = { drawnCanopy(cm?: number): number | undefined; MIN_DRAW_CM: number };
// the script only defines functions at load; THREE is used when something is drawn
const sandbox: { window: { Viewer3D?: V } } = { window: {} };
runInNewContext(readFileSync(join(__dirname, "..", "..", "..", "mockup", "viewer3d.js"), "utf8"), sandbox);
const v = sandbox.window.Viewer3D!;

describe("3D minimum drawn width", () => {
  it("is 5 cm (D85)", () => expect(v.MIN_DRAW_CM).toBe(5));
  it("draws 3 cm at 5 cm, keeps 5 cm and 30 cm", () => {
    expect(v.drawnCanopy(3)).toBe(5);
    expect(v.drawnCanopy(5)).toBe(5);
    expect(v.drawnCanopy(30)).toBe(30);
  });
  it("leaves a plant without a measured width to the shape's default", () => expect(v.drawnCanopy(undefined)).toBeUndefined());
});
