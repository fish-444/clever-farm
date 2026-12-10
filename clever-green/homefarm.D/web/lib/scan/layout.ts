// D108: 3D auto layout. No stored coordinates are read (x / z / place_row / place_slot are ignored).
import type { Plant } from "./contract";

/** Placeholder row width when the place has no width_cm (owner to decide). */
export const PLACEHOLDER_ROW_CM = 60;
/** Placeholder depth when the place has no depth_cm (same as the old 3D default). */
export const PLACEHOLDER_DEPTH_CM = 40;
/** Room a plant with no measured width takes (the shape presets draw 18-25 cm). Placeholder. */
export const UNMEASURED_CM = 20;
/** Smallest drawn width (D84, changed to 5 cm by the places prompt). */
export const MIN_CANOPY_CM = 5;

/** Registration order: when it came to this place (moved) or was registered; ties keep the list order. */
export function placeOrder(plants: Plant[]): Plant[] {
  const at = (p: Plant) => Date.parse(p.placed_at ?? p.created_at ?? "") || 0;
  return plants.map((p, i) => ({ p, i })).sort((a, b) => at(a.p) - at(b.p) || a.i - b.i).map((x) => x.p);
}

export function drawnCanopy(p: Plant): number | undefined {
  return p.canopy_cm == null ? undefined : Math.max(p.canopy_cm, MIN_CANOPY_CM);
}

/** Left to right from the front; a new row behind when the row is full. Positions in cm, centre of the place = 0. */
export function autoLayout(plants: Plant[], widthCm: number | null, depthCm: number | null) {
  const W = widthCm ?? PLACEHOLDER_ROW_CM;
  const D = depthCm ?? PLACEHOLDER_DEPTH_CM;
  const out: { plant: Plant; order: number; x: number; z: number }[] = [];
  let x = 0;
  let rowZ = 0;
  let rowDepth = 0;
  placeOrder(plants).forEach((p, i) => {
    const size = drawnCanopy(p) ?? UNMEASURED_CM;
    if (x > 0 && x + size > W) {
      rowZ += rowDepth;
      x = 0;
      rowDepth = 0;
    }
    out.push({ plant: p, order: i + 1, x: -W / 2 + x + size / 2, z: D / 2 - rowZ - size / 2 });
    x += size;
    rowDepth = Math.max(rowDepth, size);
  });
  return out;
}
