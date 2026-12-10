// Named places (D102, D103): a place is a greenhouse row with a free name and one of two kinds.
import type { Greenhouse, PlaceKind, Plant } from "./contract";

export const PLACE_KINDS: { id: PlaceKind; label: string }[] = [
  { id: "shelf", label: "선반" },
  { id: "window", label: "창가" },
];

export function kindOf(g: Pick<Greenhouse, "kind">): PlaceKind {
  return g.kind ?? "shelf";
}

/** The line a refused place change shows. */
export class PlaceError extends Error {}

export interface GreenhousePatch {
  name?: string;
  kind?: PlaceKind;
  /** Archive the place (there is no way back yet). */
  archived?: true;
  photos_per_scan?: number;
}

// Same rule as the database index workbenches_name_per_user: case and spaces do not count.
const norm = (name: string) => name.replace(/\s/g, "").toLowerCase();

/**
 * Refuses a new name or a change before it is sent (the database index refuses it too).
 * id = null for a new place; activePlants = plants still in the place (archive is blocked then).
 */
export function checkPlace(places: Greenhouse[], id: string | null, patch: GreenhousePatch, activePlants = 0): void {
  if (patch.name !== undefined) {
    const name = patch.name.trim();
    if (!name) throw new PlaceError("이름을 적어 주세요.");
    if (name.length > 60) throw new PlaceError("이름은 60자까지예요.");
    if (places.some((g) => g.id !== id && !g.archived_at && norm(g.name) === norm(name)))
      throw new PlaceError("같은 이름의 장소가 있어요.");
  }
  if (patch.archived && activePlants > 0) throw new PlaceError(`식물 ${activePlants}개가 있어서 보관할 수 없어요. 먼저 다른 곳으로 옮기거나 보관해 주세요.`);
}

/** D107: only active plants move, and only into a place that is not archived. Refusals carry the line to show. */
export function checkMove(s: { greenhouses: Greenhouse[]; plants: Plant[] }, plantIds: string[], to: string): void {
  const target = s.greenhouses.find((g) => g.id === to);
  if (!target || target.archived_at) throw new PlaceError("보관한 장소로는 옮길 수 없어요.");
  if (plantIds.length === 0) throw new PlaceError("옮길 식물을 골라 주세요.");
  for (const id of plantIds) {
    const p = s.plants.find((x) => x.plant_id === id);
    if (!p) throw new Error(`unknown plant ${id}`);
    if (p.status !== "active") throw new PlaceError("보관한 식물은 옮길 수 없어요. 먼저 되살려 주세요.");
  }
}
