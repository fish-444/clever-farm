// Per-plant measurement after a plant photo is saved (decisions D78, D79; contract: homefarm.C docs/app_api.md §7).
// Address: POST {NEXT_PUBLIC_MEASURE_URL}/v1/measure on the D analysis server (R1 WP1; the old C route stays).
// The server measures and stores nothing; this browser code writes the observations row (D64) and the photo's
// analysis_status. Saving the record never depends on it: callers fire it after the save and do not wait.
import type { SupabaseClient } from "@supabase/supabase-js";

/** Response of POST /v1/measure (schema homefarm-c-plant-measure-1). */
export interface PlantMeasure {
  schema: "homefarm-c-plant-measure-1";
  plant_id: string;
  photo: string;
  photo_size: { w: number; h: number };
  measured_at: string;
  engine: { name: string; model_name: string; model_version: string; canopy: string | null; leaf: string | null };
  measured: {
    leaf_count: number;
    size_class: string | null;
    canopy_cm: number | null;
    leaf_max_cm: number | null;
    colour_box_rgb: [number, number, number] | null;
    colour_box_leaves: number | null;
    colour_box_of: number | null;
    colour_box_via: string | null;
  };
  /** Why leaf stages are missing (R1 WP3): ok, or no_key / network_error / off / model_missing. The values above come back anyway. */
  stage_status?: StageStatus;
  limits: string[];
}

export type StageStatus = "ok" | "no_key" | "network_error" | "off" | "model_missing";

export interface MeasurePhoto {
  id: string;
  path: string;
  plant_id: string | null;
  taken_on: string;
}

export type MeasureStatus = "none" | "done" | "failed";

/** Measure one saved plant photo. Never throws: the outcome is the photo's analysis_status. */
export async function measurePlantPhoto(
  supabase: SupabaseClient,
  url: string,
  photo: MeasurePhoto,
  fetchFn: typeof fetch = fetch,
): Promise<MeasureStatus> {
  if (!url || !photo.plant_id) return "none"; // no measure server configured, or a photo of no plant
  const mark = (status: string) => supabase.from("photos").update({ analysis_status: status }).eq("id", photo.id);
  try {
    await mark("pending");
    const { data } = await supabase.auth.getSession();
    const token = data.session?.access_token;
    if (!token) throw new Error("not signed in");
    const response = await fetchFn(`${url.replace(/\/$/, "")}/v1/measure`, {
      method: "POST",
      headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
      body: JSON.stringify({ photo_path: photo.path, plant_id: photo.plant_id, crop: null }),
    });
    if (!response.ok) throw new Error(`measure failed (${response.status})`);
    const result = (await response.json()) as PlantMeasure;
    const { error } = await supabase.from("observations").insert({
      plant_id: photo.plant_id,
      on_date: photo.taken_on,
      src: "analyze",
      engine: result.engine.name,
      model_name: result.engine.model_name,
      model_version: result.engine.model_version,
      measured: { ...result.measured, limits: result.limits, stage_status: result.stage_status ?? null },
      photo_id: photo.id,
    });
    if (error) throw new Error("observation could not be saved");
    await mark("done");
    return "done";
  } catch {
    await Promise.resolve(mark("failed")).catch(() => undefined);
    return "failed";
  }
}

/** What the 기록 tab shows for one measurement: the same words as the homefarm.C plant card (size, cm, leaf colour). */
export interface MeasureView {
  /** size_class, e.g. "중품"; "미검출" when nothing was found. */
  size: string;
  found: boolean;
  text: string;
  colour: [number, number, number] | null;
  /** Short notice when the leaf stage was not read; null when it was, or for records older than R1. */
  stage: string | null;
}

const STAGE_NOTICE: Record<Exclude<StageStatus, "ok">, string> = {
  off: "잎 단계는 꺼 둠",
  no_key: "잎 단계는 연결 안 됨",
  network_error: "잎 단계는 연결 안 됨",
  model_missing: "잎 단계는 연결 안 됨",
};

export function measureView(
  m: (Partial<PlantMeasure["measured"]> & { stage_status?: StageStatus | null }) | null | undefined,
): MeasureView {
  const st = m?.stage_status;
  const stage = st && st !== "ok" ? (STAGE_NOTICE[st] ?? null) : null;
  const size = m?.size_class || "미검출";
  const found = size !== "미검출" && (m?.leaf_count ?? 0) > 0;
  if (!found) return { size: "미검출", found: false, text: "잎이 잡히지 않았어요. 포기 하나가 가운데 오게 다시 찍어 보세요", colour: null, stage };
  // as homefarm.C static/index.html: canopy size first, the biggest leaf only when there is no canopy
  const cm = m?.canopy_cm != null ? `포기 ${m.canopy_cm}cm` : m?.leaf_max_cm != null ? `잎 ${m.leaf_max_cm}cm` : "";
  const rgb = m?.colour_box_rgb;
  return {
    size,
    found,
    text: [cm, `잎 ${m?.leaf_count}장`].filter(Boolean).join(" · "),
    colour: rgb && rgb.length === 3 ? (rgb.map((v) => Math.round(v)) as [number, number, number]) : null,
    stage,
  };
}
