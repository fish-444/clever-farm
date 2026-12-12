// ShelfStore on Supabase (tables, Storage, the save_shelf_state function) and the analysis server.
// Runs in the browser with the signed-in user's session: Row Level Security limits everything to own rows.
import type { SupabaseClient } from "@supabase/supabase-js";
import { createClient } from "@/lib/supabase/client";
import type { AnalyzeRequest, LoadedState, ShelfChange, ShelfStore } from "./backend-repository";
import { StaleStateError } from "./backend-repository";
import type { Greenhouse, ItemState, OwnerAction, Plant, Scan, ScanRecord, ShapesAnswer } from "./contract";
import { asChoice, legacyCropId, type CropChoice } from "./crops";
import { preparePhoto } from "./prepare-photo";
import { PlaceError, type GreenhousePatch } from "./place";
import type { NewGreenhouse } from "./repository";

import { PHOTO_BUCKET as BUCKET } from "../account/storage-list";
// Grid used for a workbench that has none stored (created outside these screens).
const DEFAULT_GRID = { rows: 3, slots: 5 };
const SIGNED_URL_SECONDS = 3600;
// The analysis can take tens of seconds (contract); give up after this and show "분석 다시 시도".
const ANALYZE_TIMEOUT_MS = 120_000;

type Row = Record<string, unknown>;

function toGreenhouse(r: Row): Greenhouse {
  return {
    id: r.id as string,
    name: r.name as string,
    rows: (r.grid_rows as number | null) ?? DEFAULT_GRID.rows,
    slots: (r.grid_slots as number | null) ?? DEFAULT_GRID.slots,
    width_cm: r.width_cm === null ? null : Number(r.width_cm),
    depth_cm: r.depth_cm === null ? null : Number(r.depth_cm),
    light: r.light_type as string,
    kind: (r.kind as Greenhouse["kind"]) ?? "shelf",
    archived_at: (r.archived_at as string | null) ?? null,
    photos_per_scan: (r.photos_per_scan as number | null) ?? null,
  };
}

function toPlant(r: Row): Plant {
  return {
    plant_id: r.id as string,
    greenhouse_id: r.workbench_id as string,
    name: r.name as string,
    crop: r.crop_group
      ? {
          group: r.crop_group as CropChoice["group"],
          name: (r.crop_name as string | null) ?? null,
          name_source: (r.crop_name_source as CropChoice["name_source"]) ?? null,
          shape: r.shape_key as string,
          shape_source: r.shape_source as CropChoice["shape_source"],
        }
      : null,
    plant_status: (r.plant_status as string | null) ?? null,
    cultivar_name: (r.cultivar_name as string | null) ?? null,
    row: (r.place_row as number | null) ?? null,
    slot: (r.place_slot as number | null) ?? null,
    status: r.status as Plant["status"],
    archived_at: r.archived_at ? new Date(r.archived_at as string).toISOString() : null,
    archived_reason: (r.archived_reason as string | null) ?? null,
    registered_by: r.registered_by as Plant["registered_by"],
    created_by_scan: (r.created_by_scan as string | null) ?? null,
    created_at: (r.created_at as string | null) ?? null,
    placed_at: (r.placed_at as string | null) ?? null,
  };
}

function toScanRecord(r: Row): ScanRecord {
  return {
    scan_id: r.id as string,
    greenhouse_id: r.workbench_id as string,
    applied_at: new Date(r.at as string).toISOString(),
    scan: r.result as Scan,
    items: (r.items_state as ItemState[]).map((x) => ({ ...x, crop: asChoice(x.crop) })), // pre-D83 rows hold crop ids
    missing: r.missing as ScanRecord["missing"],
    snapshot: ((r.snapshot as Plant[] | null) ?? []).map((p) => ({ ...p, crop: asChoice(p.crop), plant_status: p.plant_status ?? null })),
    undone_at: r.undone_at ? new Date(r.undone_at as string).toISOString() : null,
  };
}

function plantRow(p: Plant): Row {
  return {
    id: p.plant_id,
    workbench_id: p.greenhouse_id,
    name: p.name,
    crop: legacyCropId(p.crop), // old column, kept until nothing reads it (D83)
    crop_group: p.crop?.group ?? null,
    crop_name: p.crop?.name ?? null,
    crop_name_source: p.crop?.name_source ?? null,
    shape_key: p.crop?.shape ?? null,
    shape_source: p.crop?.shape_source ?? null,
    plant_status: p.plant_status,
    status_source: p.plant_status ? "user" : null,
    cultivar_name: p.cultivar_name,
    place_row: p.row,
    place_slot: p.slot,
    status: p.status,
    archived_at: p.archived_at,
    archived_reason: p.archived_reason,
    registered_by: p.registered_by,
    created_by_scan: p.created_by_scan,
  };
}

function scanRow(r: ScanRecord): Row {
  return {
    id: r.scan_id,
    workbench_id: r.greenhouse_id,
    at: r.applied_at,
    kind: "shelf",
    result: r.scan,
    items_state: r.items,
    missing: r.missing,
    snapshot: r.snapshot,
    undone_at: r.undone_at,
  };
}

const PAGE = 1000; // the most rows the API answers at once

/** All rows of one query, page by page; `{ data, error }` like a single query. */
async function pages(page: (from: number, to: number) => PromiseLike<{ data: Row[] | null; error: unknown }>) {
  const data: Row[] = [];
  for (let from = 0; ; from += PAGE) {
    const r = await page(from, from + PAGE - 1);
    if (r.error || !r.data) return { data, error: r.error ?? new Error("no data") };
    data.push(...r.data);
    if (r.data.length < PAGE) return { data, error: null };
  }
}

export class SupabaseStore implements ShelfStore {
  constructor(
    private supabase: SupabaseClient = createClient(),
    private analysisUrl: string = process.env.NEXT_PUBLIC_ANALYSIS_URL ?? "",
  ) {}

  private async userId(): Promise<string> {
    const { data } = await this.supabase.auth.getSession();
    const id = data.session?.user.id;
    if (!id) throw new Error("not signed in");
    return id;
  }

  async load(): Promise<LoadedState> {
    // every page: the API answers at most 1000 rows, and the newest scans are the last ones (D129 survey #23)
    const [w, p, s, o] = await Promise.all([
      pages((a, b) => this.supabase
        .from("workbenches")
        .select("id,name,grid_rows,grid_slots,width_cm,depth_cm,light_type,kind,archived_at,photos_per_scan,scan_version")
        .order("created_at").order("id")
        .range(a, b)),
      pages((a, b) => this.supabase
        .from("plants")
        .select(
          "id,workbench_id,name,crop_group,crop_name,crop_name_source,shape_key,shape_source,plant_status,cultivar_name,place_row,place_slot,status,archived_at,archived_reason,registered_by,created_by_scan,created_at,placed_at",
        )
        .is("deleted_at", null) // a plant in the trash (D70) is not part of the shelf until it is restored
        .order("created_at").order("id")
        .range(a, b)),
      pages((a, b) => this.supabase
        .from("scans")
        .select("id,workbench_id,at,result,items_state,missing,snapshot,undone_at")
        .eq("kind", "shelf")
        .order("at").order("id")
        .range(a, b)),
      // latest measured canopy per plant (W-P), only for the 3D size (D83 choice 5)
      this.supabase
        .from("observations")
        .select("plant_id,measured")
        .eq("src", "analyze")
        .order("on_date", { ascending: false })
        .order("created_at", { ascending: false }),
    ]);
    if (w.error || p.error || s.error) throw new Error("load failed");
    const canopy = new Map<string, number>();
    for (const r of o.error ? [] : o.data) {
      const cm = (r.measured as { canopy_cm?: unknown } | null)?.canopy_cm;
      if (typeof cm === "number" && cm > 0 && !canopy.has(r.plant_id as string)) canopy.set(r.plant_id as string, cm);
    }
    const versions: Record<string, number> = {};
    for (const r of w.data) versions[r.id as string] = r.scan_version as number;
    return {
      state: {
        greenhouses: w.data.map(toGreenhouse),
        plants: p.data.map((r) => ({ ...toPlant(r), canopy_cm: canopy.get(r.id as string) ?? null })),
        scans: s.data.map(toScanRecord),
        actions: [],
      },
      versions,
    };
  }

  async save(change: ShelfChange): Promise<void> {
    const { error } = await this.supabase.rpc("save_shelf_state", {
      p_versions: change.versions,
      p_scans: change.scans.map(scanRow),
      p_plants: change.plants.map(plantRow),
      p_deleted_plants: change.deletedPlantIds,
      p_actions: change.actions.map((a) => ({
        at: a.at,
        scan_id: a.scan_id,
        item_id: a.item_id,
        plant_id: a.plant_id,
        field: a.field,
        old: a.old ?? null,
        new: a.new ?? null,
      })),
    });
    if (!error) return;
    if (error.code === "40001") throw new StaleStateError();
    throw new Error(`save failed (${error.code ?? "unknown"})`);
  }

  async createGreenhouse(input: NewGreenhouse): Promise<string> {
    const { data, error } = await this.supabase
      .from("workbenches")
      .insert({ name: input.name, light_type: input.light, grid_rows: input.rows, grid_slots: input.slots, kind: input.kind ?? "shelf" })
      .select("id")
      .single();
    if (error?.code === "23505") throw new PlaceError("같은 이름의 장소가 있어요.");
    if (error) throw new Error("greenhouse could not be created");
    return data.id as string;
  }

  async updateGreenhouse(id: string, patch: GreenhousePatch): Promise<void> {
    const row = {
      name: patch.name,
      kind: patch.kind,
      archived_at: patch.archived ? new Date().toISOString() : undefined,
      photos_per_scan: patch.photos_per_scan,
    };
    const { error } = await this.supabase.from("workbenches").update(row).eq("id", id);
    if (error?.code === "23505") throw new PlaceError("같은 이름의 장소가 있어요.");
    if (error) throw new Error("place could not be changed");
  }

  async movePlants(plantIds: string[], to: string): Promise<string[]> {
    const { data, error } = await this.supabase.rpc("move_plants", { p_plant_ids: plantIds, p_to_workbench: to });
    if (error?.code === "22023") throw new PlaceError("옮길 수 없어요. 보관한 식물이거나 보관한 장소예요.");
    if (error) throw new Error("plants could not be moved");
    return ((data as { from?: string[] } | null)?.from ?? []) as string[];
  }

  async uploadScanPhoto(greenhouseId: string, photo: Blob) {
    const userId = await this.userId();
    const prepared = await preparePhoto(photo);
    const photoId = crypto.randomUUID();
    const month = new Date().toISOString().slice(0, 7);
    const path = `${userId}/${greenhouseId}/${month}/${photoId}.jpg`;
    const up = await this.supabase.storage.from(BUCKET).upload(path, prepared.blob, { contentType: "image/jpeg" });
    if (up.error) throw new Error("photo upload failed");
    const row = await this.supabase.from("photos").insert({
      id: photoId,
      workbench_id: greenhouseId,
      kind: "scan",
      storage_path: path,
      width: prepared.width,
      height: prepared.height,
      analysis_status: "pending",
    });
    if (row.error) {
      await this.supabase.storage.from(BUCKET).remove([path]); // do not leave a file without a row
      throw new Error("photo record failed");
    }
    return { photoId, path };
  }

  async markPhoto(photoId: string, status: "done" | "failed", scanId: string | null): Promise<void> {
    const patch: Row = { analysis_status: status };
    if (scanId) patch.scan_id = scanId;
    const { error } = await this.supabase.from("photos").update(patch).eq("id", photoId);
    if (error) throw new Error(error.message);
  }

  async analyze(request: AnalyzeRequest): Promise<Scan> {
    if (!this.analysisUrl) throw new Error("analysis server not configured");
    const { data } = await this.supabase.auth.getSession();
    const token = data.session?.access_token;
    if (!token) throw new Error("not signed in");
    const response = await fetch(`${this.analysisUrl.replace(/\/$/, "")}/v1/scan`, {
      method: "POST",
      headers: { "content-type": "application/json", authorization: `Bearer ${token}` },
      body: JSON.stringify(request),
      signal: AbortSignal.timeout(ANALYZE_TIMEOUT_MS),
    });
    if (!response.ok) throw new Error(`analysis failed (${response.status})`);
    return (await response.json()) as Scan;
  }

  async shapes(scanId: string, photoPath: string, items: { item_id: string; box: number[] }[]): Promise<ShapesAnswer> {
    const { data } = await this.supabase.auth.getSession();
    const token = data.session?.access_token;
    if (!this.analysisUrl || !token) throw new Error("analysis server not reachable");
    const response = await fetch(`${this.analysisUrl.replace(/\/$/, "")}/v1/scan/${encodeURIComponent(scanId)}/shapes`, {
      method: "POST",
      headers: { "content-type": "application/json", authorization: `Bearer ${token}` },
      body: JSON.stringify({ photo_path: photoPath, items }),
      signal: AbortSignal.timeout(ANALYZE_TIMEOUT_MS),
    });
    if (!response.ok) throw new Error(`shapes failed (${response.status})`);
    return (await response.json()) as ShapesAnswer;
  }

  async listActions(): Promise<OwnerAction[]> {
    const { data, error } = await this.supabase
      .from("corrections")
      .select("id,corrected_at,scan_id,item_id,plant_id,field,original_value,corrected_value")
      .order("corrected_at");
    if (error) throw new Error("actions could not be read");
    return data.map((r) => ({
      action_id: r.id as string,
      at: new Date(r.corrected_at as string).toISOString(),
      scan_id: (r.scan_id as string | null) ?? null,
      item_id: (r.item_id as string | null) ?? null,
      plant_id: (r.plant_id as string | null) ?? null,
      field: r.field as string,
      old: r.original_value,
      new: r.corrected_value,
      registered_by: "owner",
    }));
  }

  async photoUrl(path: string): Promise<string> {
    const { data, error } = await this.supabase.storage.from(BUCKET).createSignedUrl(path, SIGNED_URL_SECONDS);
    if (error) throw new Error("photo link failed");
    return data.signedUrl;
  }
}
