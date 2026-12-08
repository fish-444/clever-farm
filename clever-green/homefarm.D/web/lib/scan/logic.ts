// Pure shelf-scan state rules: state in, new state out. Used by FixtureRepository; a real backend
// implements the same operations on the server. No threshold numbers here: C's registration_status decides.
import type {
  Greenhouse,
  ItemMark,
  ItemState,
  OwnerAction,
  Plant,
  Scan,
  ScanItem,
  ScanRecord,
  ShelfScanFixture,
} from "./contract";
import { asChoice, cropFromContract, cropShort, UNDO_WINDOW_HOURS, type CropChoice } from "./crops";

export interface DemoState {
  greenhouses: Greenhouse[];
  plants: Plant[];
  scans: ScanRecord[];
  actions: OwnerAction[];
}

export type ItemAction =
  | { kind: "confirm" }
  | { kind: "link"; plantId: string | "new" }
  | { kind: "not_plant" }
  | { kind: "crop"; crop: CropChoice }
  | { kind: "place"; row: number; slot: number }
  | { kind: "name"; name: string }
  | { kind: "cultivar"; value: string }
  | { kind: "status"; value: string };

/** Owner edits of a plant outside a scan. plant_status: "" clears it. */
export type PlantPatch = { name?: string; crop?: CropChoice; cultivar_name?: string; plant_status?: string };

export type MissingAction = { kind: "keep" } | { kind: "moved"; greenhouseId: string | null } | { kind: "gone" };

export type Choice = "confirm" | "link" | "not_plant" | "crop" | "place";

export const MARK_LABEL: Record<ItemMark, string> = {
  auto: "자동 등록",
  needs_check: "확인 필요",
  confirmed: "확인함",
  edited: "확인함",
  excluded: "제외",
};

export const GONE_REASON = "없어졌어요";

type Ctx = { now: string; scan_id: string | null; item_id: string | null };

export function initialState(f: ShelfScanFixture): DemoState {
  const s = structuredClone({ greenhouses: f.demo_seed.greenhouses, plants: f.demo_seed.plants, scans: [], actions: [] });
  // the fixture file still has pre-D83 crop ids
  for (const p of s.plants) Object.assign(p, { crop: asChoice(p.crop), plant_status: p.plant_status ?? null });
  return s;
}

export function placeLabel(row: number | null, slot: number | null): string {
  return row == null || slot == null ? "자리 미정" : `${row}-${slot}`;
}

/** "<작물> <n>" with the smallest number not used by any plant of the greenhouse, archived ones included. */
export function autoName(plants: Plant[], greenhouseId: string, crop: CropChoice | null): string {
  const base = cropShort(crop);
  const used = new Set(
    plants
      .filter((p) => p.greenhouse_id === greenhouseId && p.name.startsWith(base + " "))
      .map((p) => Number(p.name.slice(base.length + 1))),
  );
  let n = 1;
  while (used.has(n)) n++;
  return `${base} ${n}`;
}

export function summarize(rec: ScanRecord) {
  const n = { auto: 0, needs_check: 0, confirmed: 0, edited: 0, excluded: 0, missing: rec.missing.length };
  for (const x of rec.items) n[x.mark]++;
  return n;
}

function log(s: DemoState, c: Ctx, plant_id: string | null, field: string, oldV: unknown, newV: unknown) {
  if (JSON.stringify(oldV) === JSON.stringify(newV)) return;
  s.actions.push({
    action_id: `a${s.actions.length + 1}`,
    at: c.now,
    scan_id: c.scan_id,
    item_id: c.item_id,
    plant_id,
    field,
    old: oldV,
    new: newV,
    registered_by: "owner",
  });
}

function plantOf(s: DemoState, id: string | null): Plant | undefined {
  return id == null ? undefined : s.plants.find((p) => p.plant_id === id);
}

function isActiveIn(s: DemoState, id: string | null, greenhouseId: string): boolean {
  const p = plantOf(s, id);
  return !!p && p.status === "active" && p.greenhouse_id === greenhouseId;
}

function recordOf(s: DemoState, scanId: string): ScanRecord {
  const rec = s.scans.find((r) => r.scan_id === scanId);
  if (!rec) throw new Error(`unknown scan ${scanId}`);
  return rec;
}

/** Owner move; an occupied place swaps with the plant already there. */
function placePlant(s: DemoState, c: Ctx, p: Plant, row: number | null, slot: number | null) {
  const other = s.plants.find(
    (o) => o !== p && o.status === "active" && o.greenhouse_id === p.greenhouse_id && o.row === row && o.slot === slot,
  );
  if (other && row != null) {
    log(s, c, other.plant_id, "place", placeLabel(other.row, other.slot), placeLabel(p.row, p.slot));
    other.row = p.row;
    other.slot = p.slot;
  }
  log(s, c, p.plant_id, "place", placeLabel(p.row, p.slot), placeLabel(row, slot));
  p.row = row;
  p.slot = slot;
}

/** The plant an item would become if the owner says "맞아요". */
function proposedTarget(s: DemoState, rec: ScanRecord, it: ScanItem): string {
  if (it.match === "same_plant" && isActiveIn(s, it.plant_id, rec.greenhouse_id)) return it.plant_id!;
  if (it.match === "ambiguous") {
    const c = it.candidate_plant_ids.find((id) => isActiveIn(s, id, rec.greenhouse_id));
    if (c) return c;
  }
  return "new";
}

function bind(s: DemoState, rec: ScanRecord, st: ItemState, target: string, c: Ctx | null) {
  if (target === "new") {
    const base = `pl-${rec.scan.scan_id}-${st.item_id}`;
    let id = base;
    for (let k = 2; plantOf(s, id); k++) id = `${base}-${k}`;
    const p: Plant = {
      plant_id: id,
      greenhouse_id: rec.greenhouse_id,
      name: autoName(s.plants, rec.greenhouse_id, st.crop),
      crop: st.crop,
      plant_status: null,
      cultivar_name: null,
      row: st.row,
      slot: st.slot,
      status: "active",
      archived_at: null,
      archived_reason: null,
      registered_by: c ? "owner" : "auto",
      created_by_scan: rec.scan_id,
    };
    s.plants.push(p);
    st.plant_id = id;
    st.created_plant = true;
    st.moved_from = null;
    if (c) log(s, c, id, "plant", null, p.name);
    return;
  }
  const p = plantOf(s, target);
  if (!p) throw new Error(`unknown plant ${target}`);
  if (c) log(s, c, target, "linked_item", null, st.item_id);
  st.plant_id = target;
  st.created_plant = false;
  st.moved_from = p.row !== st.row || p.slot !== st.slot ? { row: p.row, slot: p.slot } : null;
  if (c) log(s, c, target, "place", placeLabel(p.row, p.slot), placeLabel(st.row, st.slot));
  p.row = st.row;
  p.slot = st.slot;
  if (st.crop == null) st.crop = p.crop;
}

function unbind(s: DemoState, c: Ctx, st: ItemState) {
  const p = plantOf(s, st.plant_id);
  if (p && st.created_plant) {
    // Only a plant this same item created is taken back (the owner says the registration was wrong).
    log(s, c, p.plant_id, "plant", p.name, null);
    s.plants = s.plants.filter((x) => x !== p);
  } else if (p && st.moved_from) {
    log(s, c, p.plant_id, "place", placeLabel(p.row, p.slot), placeLabel(st.moved_from.row, st.moved_from.slot));
    p.row = st.moved_from.row;
    p.slot = st.moved_from.slot;
  }
  st.plant_id = null;
  st.created_plant = false;
  st.moved_from = null;
}

export function applyScan(s0: DemoState, greenhouseId: string, scan: Scan, now: string) {
  const s = structuredClone(s0);
  const n = s.scans.filter((r) => r.scan.scan_id === scan.scan_id).length;
  const rec: ScanRecord = {
    scan_id: n ? `${scan.scan_id}-${n + 1}` : scan.scan_id,
    greenhouse_id: greenhouseId,
    applied_at: now,
    scan: { ...structuredClone(scan), shelf_id: greenhouseId },
    items: [],
    missing: [],
    snapshot: structuredClone(s.plants.filter((p) => p.greenhouse_id === greenhouseId)),
    undone_at: null,
  };
  for (const it of scan.items) {
    const st: ItemState = {
      item_id: it.item_id,
      mark: it.registration_status,
      plant_id: null,
      created_plant: false,
      crop: cropFromContract(it.crop_type),
      row: it.row,
      slot: it.slot,
      moved_from: null,
      is_new: false,
    };
    const target = proposedTarget(s, rec, it);
    st.is_new = target === "new";
    if (it.match === "same_plant" && target !== "new" && st.crop == null) st.crop = plantOf(s, target)!.crop;
    if (st.crop == null) st.mark = "needs_check"; // crop "other": always asked until the owner picks a crop
    if (st.mark === "auto") bind(s, rec, st, target, null);
    rec.items.push(st);
  }
  for (const id of scan.missing_now) {
    if (isActiveIn(s, id, greenhouseId)) rec.missing.push({ plant_id: id, choice: "pending" });
  }
  s.scans.push(rec);
  return { state: s, scanId: rec.scan_id };
}

export function ownerAction(s0: DemoState, scanId: string, itemId: string, a: ItemAction, now: string): DemoState {
  const s = structuredClone(s0);
  const rec = recordOf(s, scanId);
  if (rec.undone_at) throw new Error("scan was undone");
  const st = rec.items.find((x) => x.item_id === itemId);
  const it = rec.scan.items.find((x) => x.item_id === itemId);
  if (!st || !it) throw new Error(`unknown item ${itemId}`);
  const c: Ctx = { now, scan_id: rec.scan_id, item_id: itemId };
  const oldMark = st.mark;
  const ensureBound = () => {
    if (!st.plant_id) bind(s, rec, st, proposedTarget(s, rec, it), c);
    return plantOf(s, st.plant_id)!;
  };

  switch (a.kind) {
    case "confirm":
      if (st.crop == null) throw new Error("pick a crop first");
      ensureBound();
      st.mark = "confirmed";
      break;
    case "link":
      unbind(s, c, st);
      bind(s, rec, st, a.plantId, c);
      st.mark = "edited";
      break;
    case "not_plant":
      unbind(s, c, st);
      st.mark = "excluded";
      break;
    case "crop": {
      log(s, c, st.plant_id, "crop", st.crop, a.crop);
      st.crop = a.crop;
      const p = ensureBound();
      log(s, c, p.plant_id, "plant_crop", p.crop, a.crop);
      p.crop = a.crop;
      st.mark = "edited";
      break;
    }
    case "place":
      placePlant(s, c, ensureBound(), a.row, a.slot);
      st.mark = "edited";
      break;
    case "name": {
      const p = ensureBound();
      log(s, c, p.plant_id, "name", p.name, a.name);
      p.name = a.name;
      st.mark = "edited";
      break;
    }
    case "cultivar": {
      const p = ensureBound();
      const v = a.value.trim() || null;
      log(s, c, p.plant_id, "cultivar_name", p.cultivar_name, v);
      p.cultivar_name = v;
      st.mark = "edited";
      break;
    }
    case "status": {
      const p = ensureBound();
      const v = a.value.trim() || null;
      log(s, c, p.plant_id, "plant_status", p.plant_status, v);
      p.plant_status = v;
      st.mark = "edited";
      break;
    }
  }
  log(s, c, st.plant_id, "mark", oldMark, st.mark);
  const bound = plantOf(s, st.plant_id);
  if (bound) bound.registered_by = "owner"; // the owner has now looked at it: shown as "확인함"
  // Keep every item of this scan in step with its plant's place (a swap can move another item's plant).
  for (const x of rec.items) {
    const p = plantOf(s, x.plant_id);
    if (p && p.row != null && p.slot != null) {
      x.row = p.row;
      x.slot = p.slot;
    }
  }
  return s;
}

function archive(s: DemoState, c: Ctx, p: Plant, reason: string) {
  log(s, c, p.plant_id, "status", p.status, "archived");
  p.status = "archived";
  p.archived_at = c.now;
  p.archived_reason = reason;
}

export function resolveMissing(s0: DemoState, scanId: string, plantId: string, a: MissingAction, now: string): DemoState {
  const s = structuredClone(s0);
  const rec = recordOf(s, scanId);
  const m = rec.missing.find((x) => x.plant_id === plantId);
  const p = plantOf(s, plantId);
  if (!m || !p) throw new Error(`unknown missing plant ${plantId}`);
  const c: Ctx = { now, scan_id: rec.scan_id, item_id: null };
  if (a.kind === "moved") {
    if (a.greenhouseId) {
      log(s, c, plantId, "greenhouse_id", p.greenhouse_id, a.greenhouseId);
      p.greenhouse_id = a.greenhouseId;
    }
    log(s, c, plantId, "place", placeLabel(p.row, p.slot), placeLabel(null, null));
    p.row = null;
    p.slot = null;
  } else if (a.kind === "gone") {
    archive(s, c, p, GONE_REASON);
  }
  log(s, c, plantId, "missing_choice", m.choice, a.kind);
  m.choice = a.kind;
  return s;
}

export function canUndo(s: DemoState, scanId: string, nowMs: number): boolean {
  const rec = s.scans.find((r) => r.scan_id === scanId);
  if (!rec || rec.undone_at) return false;
  const latest = s.scans.filter((r) => r.greenhouse_id === rec.greenhouse_id).at(-1);
  return latest === rec && nowMs - Date.parse(rec.applied_at) < UNDO_WINDOW_HOURS * 3_600_000;
}

/** Puts this greenhouse's plants back exactly as before the scan. The action records stay. */
export function undoScan(s0: DemoState, scanId: string, now: string): DemoState {
  if (!canUndo(s0, scanId, Date.parse(now))) throw new Error("undo not allowed");
  const s = structuredClone(s0);
  const rec = recordOf(s, scanId);
  const ids = new Set([
    ...rec.snapshot.map((p) => p.plant_id),
    ...s.plants.filter((p) => p.greenhouse_id === rec.greenhouse_id).map((p) => p.plant_id),
  ]);
  s.plants = s.plants.filter((p) => !ids.has(p.plant_id)).concat(structuredClone(rec.snapshot));
  rec.undone_at = now;
  log(s, { now, scan_id: rec.scan_id, item_id: null }, null, "scan", "applied", "undone");
  return s;
}

export function archivePlant(s0: DemoState, plantId: string, reason: string, now: string): DemoState {
  const s = structuredClone(s0);
  const p = plantOf(s, plantId);
  if (!p) throw new Error(`unknown plant ${plantId}`);
  archive(s, { now, scan_id: null, item_id: null }, p, reason);
  return s;
}

/** Back to active; if its old place is taken meanwhile, the place becomes "자리 미정". */
export function restorePlant(s0: DemoState, plantId: string, now: string): DemoState {
  const s = structuredClone(s0);
  const p = plantOf(s, plantId);
  if (!p) throw new Error(`unknown plant ${plantId}`);
  const c: Ctx = { now, scan_id: null, item_id: null };
  log(s, c, plantId, "status", p.status, "active");
  p.status = "active";
  p.archived_at = null;
  p.archived_reason = null;
  const taken = s.plants.some(
    (o) => o !== p && o.status === "active" && o.greenhouse_id === p.greenhouse_id && o.row === p.row && o.slot === p.slot,
  );
  if (taken && p.row != null) {
    log(s, c, plantId, "place", placeLabel(p.row, p.slot), placeLabel(null, null));
    p.row = null;
    p.slot = null;
  }
  return s;
}

export function setPlantPlace(s0: DemoState, plantId: string, row: number, slot: number, now: string): DemoState {
  const s = structuredClone(s0);
  const p = plantOf(s, plantId);
  if (!p) throw new Error(`unknown plant ${plantId}`);
  placePlant(s, { now, scan_id: null, item_id: null }, p, row, slot);
  p.registered_by = "owner";
  return s;
}

export function updatePlant(
  s0: DemoState,
  plantId: string,
  patch: PlantPatch,
  now: string,
): DemoState {
  const s = structuredClone(s0);
  const p = plantOf(s, plantId);
  if (!p) throw new Error(`unknown plant ${plantId}`);
  const c: Ctx = { now, scan_id: null, item_id: null };
  if (patch.name !== undefined) {
    log(s, c, plantId, "name", p.name, patch.name);
    p.name = patch.name;
  }
  if (patch.crop !== undefined) {
    log(s, c, plantId, "crop", p.crop, patch.crop);
    p.crop = patch.crop;
  }
  if (patch.cultivar_name !== undefined) {
    const v = patch.cultivar_name.trim() || null;
    log(s, c, plantId, "cultivar_name", p.cultivar_name, v);
    p.cultivar_name = v;
  }
  if (patch.plant_status !== undefined) {
    const v = patch.plant_status.trim() || null;
    log(s, c, plantId, "plant_status", p.plant_status, v);
    p.plant_status = v;
  }
  p.registered_by = "owner";
  return s;
}

/** One-line reason and the choices that fit, for a needs_check item. No fixed numbers: the weakest part wins. */
export function itemReason(plants: Plant[], it: ScanItem, st: ItemState): { text: string; choices: Choice[] } {
  if (st.crop == null) return { text: "종류 확인 필요 — 어떤 작물인지 골라 주세요", choices: ["crop", "not_plant"] };
  if (it.association === "pot_without_canopy")
    return { text: "화분은 보이는데 식물이 잘 안 보여요", choices: ["confirm", "not_plant"] };
  if (it.match === "ambiguous") {
    const names = it.candidate_plant_ids.map((id) => plants.find((p) => p.plant_id === id)?.name).filter(Boolean);
    const who = names.length ? `"${names.join('", "')}"` : "전에 있던 식물";
    return { text: `${who} 인지 확실하지 않아요`, choices: ["confirm", "link", "not_plant"] };
  }
  if (it.association === "ambiguous")
    return { text: "어느 화분의 식물인지 확실하지 않아요", choices: ["confirm", "place", "not_plant"] };
  if (it.slot_reason) return { text: `칸이 확실하지 않아요 (${it.slot_reason})`, choices: ["confirm", "place"] };
  if (it.association === "canopy_without_pot")
    return { text: "화분이 가려져 있어요", choices: ["confirm", "place", "not_plant"] };
  // a null part has no model behind it (crop today): it cannot be the weakest
  const weakest = (Object.entries(it.confidence_parts) as [keyof ScanItem["confidence_parts"], number | null][])
    .filter((e): e is [keyof ScanItem["confidence_parts"], number] => e[1] != null)
    .sort((a, b) => a[1] - b[1])[0][0];
  const byPart = {
    crop: { text: "작물이 확실하지 않아요", choices: ["confirm", "crop"] },
    slot: { text: "칸이 확실하지 않아요", choices: ["confirm", "place"] },
    match: { text: "전에 있던 식물과 같은지 확실하지 않아요", choices: ["confirm", "link"] },
    detector: { text: "식물인지 확실하지 않아요", choices: ["confirm", "not_plant"] },
    association: { text: "어느 화분의 식물인지 확실하지 않아요", choices: ["confirm", "place", "not_plant"] },
  } satisfies Record<string, { text: string; choices: Choice[] }>;
  return byPart[weakest];
}
