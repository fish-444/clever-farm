// Shelf-scan data contract, written by hand from docs/shelf_scan_contract_draft.md (draft, before C's S0 report).
// Field names are the contract names. Fields marked "D-side addition" are not in C's draft yet.
import type { CropChoice } from "./crops";

/** [x1, y1, x2, y2] in pixels of the upright photo. */
export type Box = [number, number, number, number];
export type Association = "matched" | "canopy_without_pot" | "pot_without_canopy" | "ambiguous";
export type ContractCrop = "alocasia" | "tomato" | "other";
export type Match = "same_plant" | "new_plant" | "ambiguous";
export type RegistrationStatus = "auto" | "needs_check";
export type RegisteredBy = "auto" | "owner";

export interface ConfidenceParts {
  detector: number;
  association: number;
  slot: number;
  crop: number | null; // null: no crop classifier behind it (real engine today)
  match: number;
}

export interface ScanItem {
  item_id: string;
  canopy_box: Box | null; // D-side addition: null when association is pot_without_canopy
  pot_box: Box | null;
  association: Association;
  row: number;
  slot: number;
  slot_reason: string | null;
  crop_type: ContractCrop;
  crop_prob: number | null; // null until a crop classifier exists; never the detector score
  match: Match;
  plant_id: string | null;
  candidate_plant_ids: string[]; // D-side addition, to confirm with C: candidates when match is "ambiguous"
  confidence: number;
  confidence_parts: ConfidenceParts;
  registration_status: RegistrationStatus;
  registered_by: RegisteredBy;
  leaf_count?: number | null; // D-side addition (real engine, D68): leaf v14 boxes whose centre is in canopy_box
}

export interface Scan {
  scan_id: string;
  photo: string;
  photo_size: { w: number; h: number }; // D-side addition, to confirm with C: needed to draw boxes
  taken_at: string;
  shelf_id: string; // one greenhouse = one shelf: this is the greenhouse (workbench) id
  engine: Record<string, string>;
  items: ScanItem[];
  missing_now: string[];
  grid_trusted?: boolean; // D-side addition (D69): false = an empty shelf edge may have shifted places; absent = true
  summary: { by_status: Record<string, number>; by_match: Record<string, number> };
}

// ---- D-side additions, to confirm with C ----

export interface Greenhouse {
  id: string;
  name: string;
  rows: number;
  slots: number;
  width_cm: number | null;
  depth_cm: number | null;
  light: string;
}

export type PlantStatus = "active" | "archived";

export interface Plant {
  plant_id: string;
  greenhouse_id: string;
  name: string;
  crop: CropChoice | null; // group, name and 3D shape (D83); null = not chosen yet
  plant_status: string | null; // owner-entered, free text (D83)
  canopy_cm?: number | null; // latest measured canopy width (W-P), for the 3D size; not saved with the plant
  cultivar_name: string | null; // owner-entered, optional
  row: number | null; // null = place not decided
  slot: number | null;
  status: PlantStatus;
  archived_at: string | null;
  archived_reason: string | null;
  registered_by: RegisteredBy;
  created_by_scan: string | null;
}

/** One owner change: one field, old and new value. Kept forever (C learns only from owner-confirmed values). */
export interface OwnerAction {
  action_id: string;
  at: string;
  scan_id: string | null;
  item_id: string | null;
  plant_id: string | null;
  field: string;
  old: unknown;
  new: unknown;
  registered_by: "owner";
}

/** What the screen shows for an item: auto / needs_check from C, the rest after the owner acts. */
export type ItemMark = "auto" | "needs_check" | "confirmed" | "edited" | "excluded";

export interface ItemState {
  item_id: string;
  mark: ItemMark;
  plant_id: string | null; // plant this item is registered as; null while unresolved or excluded
  created_plant: boolean; // true if this item created that plant
  crop: CropChoice | null;
  row: number;
  slot: number;
  moved_from: { row: number | null; slot: number | null } | null;
  is_new: boolean;
}

export type MissingChoice = "pending" | "keep" | "moved" | "gone";

export interface ScanRecord {
  scan_id: string; // unique per applied scan
  greenhouse_id: string;
  applied_at: string;
  scan: Scan;
  items: ItemState[];
  missing: { plant_id: string; choice: MissingChoice }[];
  snapshot: Plant[]; // this greenhouse's plants before the scan, for undo
  undone_at: string | null;
}

export interface ShelfScanFixture {
  demo_seed: { greenhouses: Greenhouse[]; plants: Plant[] };
  scans: Scan[];
}
