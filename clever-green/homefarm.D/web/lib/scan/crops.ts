// Crop choice (D83): step 1 group (6), step 2 free-text name with autocomplete, and the 3D shape, all from
// crop_shape_map.json (D20: from a config file, not code). Group and shape are separate: the group is data,
// the shape is only the look.
import config from "./crop_shape_map.json";
import type { ContractCrop } from "./contract";

export type CropGroup = "foliage" | "leafy_veg" | "fruit_veg" | "succulent" | "flower" | "other";

export interface GroupInfo {
  key: CropGroup;
  label_ko: string;
  color: string;
  accent?: string;
  default_shape: string;
  order: number;
}

export interface ShapeInfo {
  crop_group: CropGroup;
  shape_key: string;
  label_ko: string;
  names_ko: string[];
  names_en: string[];
  autocomplete: boolean;
}

/** What the owner chose. null on a plant or item = not chosen yet ("종류 확인 필요"). */
export interface CropChoice {
  group: CropGroup;
  name: string | null;
  name_source: "list" | "free_text" | null;
  shape: string;
  shape_source: "auto" | "user";
}

export const GROUPS = [...(config.groups as GroupInfo[])].sort((a, b) => a.order - b.order);
export const SHAPES = config.shapes as ShapeInfo[];
/** Look of a plant whose crop is not chosen yet. */
export const UNKNOWN_SHAPE = "unknown_cone";

const norm = (s: string) => s.replace(/\s+/g, "").toLowerCase();
const aliases = (s: ShapeInfo) => [...s.names_ko, ...s.names_en];

export const groupInfo = (g: CropGroup) => GROUPS.find((x) => x.key === g)!;
export const shapesOf = (g: CropGroup) => SHAPES.filter((s) => s.crop_group === g);
export const shapeInfo = (k: string) => SHAPES.find((s) => s.shape_key === k) ?? SHAPES.find((s) => s.shape_key === UNKNOWN_SHAPE)!;

/** How a plant looks in 3D: not chosen = other / unknown_cone (D83). */
export function lookOf(c: CropChoice | null): { shape: string; color: string; accent?: string } {
  const g = groupInfo(c?.group ?? "other");
  return { shape: c?.shape ?? UNKNOWN_SHAPE, color: g.color, accent: g.accent };
}

/** Exact match after dropping spaces and case, only inside the group. No fuzzy matching. */
export function matchName(group: CropGroup, name: string): ShapeInfo | null {
  const n = norm(name);
  return n ? (shapesOf(group).find((s) => aliases(s).some((a) => norm(a) === n)) ?? null) : null;
}

/** Autocomplete for step 2: names of the group's shapes that contain what was typed (all when empty). */
export function suggestions(group: CropGroup, typed: string): string[] {
  const n = norm(typed);
  return shapesOf(group)
    .filter((s) => s.autocomplete)
    .flatMap((s) => s.names_ko)
    .filter((a) => norm(a).includes(n));
}

/**
 * Builds a choice from what the owner entered. The shape follows the name mapping or the group default, unless the
 * owner picked one (`shape`), which must belong to the same group.
 */
export function chooseCrop(group: CropGroup, name: string | null, shape?: string | null): CropChoice {
  if (!GROUPS.some((g) => g.key === group)) throw new Error(`unknown crop group ${group}`);
  const n = name?.trim() || null;
  const hit = n ? matchName(group, n) : null;
  if (shape && !shapesOf(group).some((s) => s.shape_key === shape)) throw new Error(`shape ${shape} is not in ${group}`);
  return {
    group,
    name: n,
    name_source: n ? (hit ? "list" : "free_text") : null,
    shape: shape ?? hit?.shape_key ?? groupInfo(group).default_shape,
    shape_source: shape ? "user" : "auto",
  };
}

/** The pre-D83 crop ids (crops.json, stored plants and scans) as a choice. Unknown ids and "other" = not chosen. */
const LEGACY: Record<string, [CropGroup, string | null]> = {
  alocasia: ["foliage", "알로카시아"],
  foliage_other: ["foliage", null],
  tomato: ["fruit_veg", "토마토"],
  lettuce: ["leafy_veg", "상추"],
  succulent: ["succulent", "다육이"],
  perilla: ["leafy_veg", "깻잎"],
};

/** Reads a stored crop value: a choice, a pre-D83 crop id, or nothing. */
export function asChoice(v: unknown): CropChoice | null {
  if (typeof v === "string") return LEGACY[v] ? chooseCrop(...LEGACY[v]) : null;
  if (v && typeof v === "object" && "group" in v && "shape" in v) return v as CropChoice;
  return null;
}

/** Value for the old plants.crop column, kept until nothing reads it (D83 choice 2). */
export function legacyCropId(c: CropChoice | null): string | null {
  if (!c) return null;
  const same = ([g, n]: [CropGroup, string | null]) => g === c.group && (n && c.name ? norm(n) === norm(c.name) : n === c.name);
  return Object.keys(LEGACY).find((k) => same(LEGACY[k])) ?? c.group;
}

/** The shelf scan has no crop classifier (D74): every crop_type it sends except a known id means "not chosen". */
export function cropFromContract(t: ContractCrop): CropChoice | null {
  return asChoice(t);
}

export function cropLabel(c: CropChoice | null): string {
  if (!c) return "종류 확인 필요";
  return c.name ? `${groupInfo(c.group).label_ko} · ${c.name}` : groupInfo(c.group).label_ko;
}

/** Base of an automatic plant name: the crop name, else the group label (D83 choice 8). */
export function cropShort(c: CropChoice | null): string {
  return c ? (c.name ?? groupInfo(c.group).label_ko) : "식물";
}

/** The provisional alocasia watering profile applies to alocasia only, as before; not chosen counts as alocasia, like
 * the old app (D83 choice 3). */
export function usesAlocasiaProfile(c: CropChoice | null): boolean {
  return c == null || (c.name != null && ["알로카시아", "alocasia"].includes(norm(c.name)));
}

/** How long "이번 스캔 되돌리기" stays (D61, value is a proposal): until the next scan or this many hours. */
export const UNDO_WINDOW_HOURS = 24;

/** D110: a suggested shape as a choice. The shape decides the group; a name the map does not know = unknown_cone (C52). */
export function shapeChoice(shape: string): CropChoice {
  const info = SHAPES.find((x) => x.shape_key === shape) ?? SHAPES.find((x) => x.shape_key === UNKNOWN_SHAPE)!;
  return chooseCrop(info.crop_group, null, info.shape_key);
}
