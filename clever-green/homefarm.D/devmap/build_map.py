"""Build the developer workflow map (W0, static) of homefarm.C + homefarm.D from the code.

    python homefarm.D/devmap/build_map.py          (any working folder; standard library only)

Writes workflow.json, gaps.csv and the inline data block of view.html next to this file.

How it is "from the code"
-------------------------
- Every node and edge below names an *anchor*: (file, regex[, after-regex]). The line number is found by
  searching the file at build time, never typed in. An edge is ``verified`` only when every anchor is found
  in code; an edge whose evidence is a doc or a comment-only promise is marked ``doc=True`` -> verified false.
- Inventory is discovered by scanning: env switches, FastAPI routes, *.pt weights (size + sha256, read only),
  registry entries, Supabase tables and their writers, contract fields vs C fields.
- ``lane`` is computed: ``app`` = reachable by data edges from the D entries (d.input.photo, d.input.plant_photo, d.input.place_picker, d.input.move_button);
  ``side_track`` = model1 / model2 / runs scripts; everything else ``unreached``.

Never read: farm_env.*, api.txt, .env* (secrets). Nothing is executed, no weights are loaded.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]                      # clever-green/
C, D = "homefarm.C", "homefarm.D"
APP = f"{C}/alocasiafarm/alocasia-farm"
D_MODELS = "C:/homefarm_data/clever_green_models"   # CG_MODELS_DIR on the laptop (homefarm.D/docs/60_scan_server_deploy.md)
SECRET_NAMES = re.compile(r"(farm_env|api\.txt|\.env)", re.I)
SKIP_DIRS = {"node_modules", ".next", "__pycache__", ".git", ".claude", "data", "runs", "_ref", "models", "tests"}

_text_cache: dict = {}


def resolve(rel: str) -> Path:
    p = Path(rel)
    return p if p.is_absolute() else ROOT / rel


def text(rel: str) -> str | None:
    if SECRET_NAMES.search(Path(rel).name):
        raise RuntimeError(f"refusing to read a secrets file: {rel}")
    if rel not in _text_cache:
        p = resolve(rel)
        _text_cache[rel] = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None
    return _text_cache[rel]


def find(rel: str, regex: str, after: str | None = None) -> int | None:
    """1-based line of the first match of regex (after the first match of ``after``, if given)."""
    t = text(rel)
    if t is None:
        return None
    lines = t.splitlines()
    start = 0
    if after:
        a = find(rel, after)
        if a is None:
            return None
        start = a - 1
    rx = re.compile(regex)
    for i in range(start, len(lines)):
        if rx.search(lines[i]):
            return i + 1
    return None


def grab(rel: str, regex: str):
    """First capture group of regex in the file, or None."""
    t = text(rel)
    m = re.search(regex, t or "")
    return m.group(1) if m and m.groups() else None


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


_sha_cache: dict = {}


def weight_info(rel: str) -> dict:
    p = resolve(rel)
    if not p.is_file():
        return {"exists": False, "bytes": None, "sha256": None}
    if rel not in _sha_cache:
        _sha_cache[rel] = {"exists": True, "bytes": p.stat().st_size, "sha256": sha_file(p)}
    return _sha_cache[rel]


# =============================================================================== curated map (anchors only)
# node: id, kind, label, source_name, group, anchor (file, regex), entry, extra
F = {   # short file names
    "scan_new": f"{D}/web/components/scan/scan-new.tsx",
    "gview": f"{D}/web/components/scan/greenhouse-view.tsx",
    "layout": f"{D}/web/lib/scan/layout.ts",
    "shape_route": f"{D}/api/shape_route.py",
    "shape_suggest": f"{C}/phone_analysis/shape_suggest.py",
    "release_ts": f"{D}/web/lib/release.ts",
    "place_flow_sql": f"{D}/supabase/migrations/20261209130050_workbench_kind_and_place_flow.sql",  # move_plants (D107)
    "backend": f"{D}/web/lib/scan/backend-repository.ts",
    "store": f"{D}/web/lib/scan/supabase-store.ts",
    "prepare": f"{D}/web/lib/scan/prepare-photo.ts",
    "logic": f"{D}/web/lib/scan/logic.ts",
    "contract": f"{D}/web/lib/scan/contract.ts",
    "watering_ts": f"{D}/web/lib/records/watering.ts",
    "records": f"{D}/web/lib/records/supabase-records.ts",
    "measure_ts": f"{D}/web/lib/records/measure.ts",
    "watering_test": f"{D}/web/lib/records/watering.test.ts",
    "engine": f"{D}/api/scan_engine.py",
    "stub": f"{D}/api/scan_stub.py",
    "run_server": f"{D}/api/run_server.py",
    "core_sql": f"{D}/supabase/migrations/20261204073657_core_schema.sql",
    "storage_sql": f"{D}/supabase/migrations/20261204073700_storage_photos.sql",
    "state_sql": f"{D}/supabase/migrations/20261207104941_crop_group_shape.sql",  # latest save_shelf_state (D83)
    "d_manifest": f"{D_MODELS}/manifest.json",
    "main": f"{APP}/main.py",
    "ext": f"{APP}/homefarm_ext.py",
    "measure_py": f"{APP}/measure.py",
    "prov": f"{APP}/providers/__init__.py",
    "pa": f"{C}/phone_analysis/measure/v14.py",            # moved from alocasia-farm/providers (R1 WP1)
    "c_photo": f"{C}/phone_analysis/measure/photo.py",
    "measure_route": f"{D}/api/measure_route.py",
    "lm": f"{APP}/providers/leaf_mask.py",
    "organ": f"{APP}/providers/organ.py",
    "raw": f"{APP}/providers/raw_extract.py",
    "truss": f"{APP}/providers/roboflow_truss_v4.py",
    "watering_py": f"{APP}/watering.py",
    "yolo_box": f"{C}/phone_analysis/providers/yolo_box.py",
    "h2": f"{C}/phone_analysis/providers/h2_tomato.py",
    "propose": f"{C}/phone_analysis/propose.py",
    "organ_pipeline": f"{C}/phone_analysis/organ_pipeline.py",
    "config": f"{C}/config/config.json",
    "organs_json": f"{C}/config/organs.json",
    "registry": f"{C}/models/registry.json",
    "model_list": f"{C}/docs/model_list.md",
    "batch": f"{C}/model2/raw_extract/batch.py",
    "extract": f"{C}/model2/raw_extract/extract.py",
    "plant_finder": f"{C}/model1/plant_finder_261208/make_notebook.py",
    "bioclip": f"{C}/model1/data_plan/notebooks/hfc-shape-export-261208/run.py",
}

POST = r'@app\.post\("{}"\)'

NODES = [
    # ---------------------------------------------------------------- D: web -> Supabase -> scan server
    ("d.input.photo", "input", "Shelf photo", "scan-new.tsx", "d_web", ("scan_new", r"scanInto\(getRepository\(\), greenhouseId, photo, parsePots\(pots\), old\)"), "ScanNew",
     {"outputs": ["Blob (image)"]}),
    ("d.input.place_picker", "input", "어디에 둘까요? (place picker)", "scan-new.tsx", "d_web", ("scan_new", r"<PlaceSheet"), "ScanNew",
     {"outputs": ["greenhouseId"], "notes": ["D106: replaces the slot step; no grid is sent"]}),
    ("d.input.move_button", "input", "장소 옮기기", "greenhouse-view.tsx", "d_web", ("gview", r"getRepository\(\)\.movePlants\(ids, to\)"), "PlantsTab",
     {"outputs": ["plant ids", "target place"], "notes": ["D107: single (plant sheet) or multi-select; 되돌리기 moves back"]}),
    ("d.code.move_plants", "code", "movePlants  (rpc)", "supabase-store.ts", "d_web", ("store", r'rpc\("move_plants"'), "SupabaseStore.movePlants", {}),
    ("d.store.move_plants", "store", "move_plants()", "Postgres function", "d_db", ("place_flow_sql", r"create or replace function public\.move_plants"), None, {}),
    ("d.code.auto_layout", "code", "autoLayout (3D)", "layout.ts", "d_web", ("layout", r"export function autoLayout"), "autoLayout",
     {"notes": ["D108: registration order, coalesce(placed_at, created_at); ignores x/z/place_row/place_slot"]}),
    ("d.input.plant_photo", "input", "개체 분석", "supabase-records.ts", "d_web", ("records", r'if \(input\.kind === "photo"\)'), "SupabaseRecords.save",
     {"outputs": ["Blob (image)", "plant_id", "taken_on"], "notes": ["W-P entry (D78): one plant, one photo"]}),
    ("d.code.add_photo", "code", "addPhoto", "supabase-records.ts", "d_web", ("records", r"private async addPhoto\("), "SupabaseRecords.addPhoto",
     {"outputs": ["photos row kind=plant", "path"]}),
    ("d.code.measure_call", "code", "measurePlantPhoto  (HTTP)", "measure.ts", "d_web", ("measure_ts", r"export async function measurePlantPhoto"),
     "POST {NEXT_PUBLIC_MEASURE_URL}/v1/measure", {"outputs": ["observations row", "analysis_status"], "sw": ["d.switch.measure_url", "d.switch.release_web"],
      "notes": ["fire and forget after the record is saved (D79)"]}),
    ("d.code.measure_route", "code", "POST /v1/measure", "scan_engine.py", "d_api", ("engine", POST.format("/v1/measure")), "/v1/measure",
     {"sw": ["d.switch.cg_release"], "inputs": ["photo_path", "plant_id", "Bearer token"], "outputs": ["homefarm-c-plant-measure-1", "stage_status"],
      "notes": ["R1 WP1: the measure address lives on the D server; analyse code = shared homefarm.C phone_analysis/measure (HOMEFARM_C_PATH)",
                "values only, writes nothing; same values as the old C route (api/tests/test_measure_parity.py)"]}),
    ("c.code.measure_route", "code", "POST /api/v1/measure  (old)", "measure.py", "c_app", ("measure_py", r'@app\.post\("/api/v1/measure"\)'), "/api/v1/measure",
     {"inputs": ["photo_path", "plant_id", "Bearer token"], "outputs": ["homefarm-c-plant-measure-1"],
      "notes": ["old route, kept and working (R1 WP1); the web no longer calls it", "calls the same shared code as the D route",
                "503 unless FARM_ENGINE=phone_analysis (v14)"]}),
    ("d.code.start_scan", "code", "startScan", "backend-repository.ts", "d_web", ("backend", r"async startScan\("), "BackendRepository.startScan",
     {"inputs": ["greenhouseId", "photo"], "outputs": ["AnalyzeRequest"]}),
    ("d.code.upload_scan_photo", "code", "uploadScanPhoto", "supabase-store.ts", "d_web", ("store", r"async uploadScanPhoto\("), "SupabaseStore.uploadScanPhoto",
     {"outputs": ["photoId", "path = <user>/<greenhouse>/<yyyy-mm>/<photoId>.jpg"]}),
    ("d.code.prepare_photo", "code", "preparePhoto", "prepare-photo.ts", "d_web", ("prepare", r"export async function preparePhoto"), "preparePhoto",
     {"outputs": ["jpeg blob", "width", "height"], "notes": ["upright, resized, location data dropped (supabase-records.ts comment)"]}),
    ("d.store.bucket_photos", "store", "Storage bucket", "photos", "d_db", ("storage_sql", r"values \('photos'"), "bucket photos", {}),
    ("d.store.photos", "store", "photos table", "public.photos", "d_db", ("core_sql", r"create table public\.photos"), None, {}),
    ("d.code.analyze", "code", "analyze  (HTTP)", "supabase-store.ts", "d_web", ("store", r"async analyze\("), "POST {NEXT_PUBLIC_ANALYSIS_URL}/v1/scan",
     {"inputs": ["shelf_id", "photo_path", "plants[]", "scan_index", "grid", "expected_pots"], "outputs": ["Scan JSON"], "sw": ["d.switch.analysis_url"]}),
    ("d.code.scan_route", "code", "POST /v1/scan  (real)", "scan_engine.py", "d_api", ("engine", POST.format("/v1/scan")), "/v1/scan",
     {"inputs": ["EngineRequest"], "outputs": ["Scan JSON", "expected_pots", "found_count", "count_status"], "sw": ["d.switch.cg_scan_engine"],
      "notes": ["server only answers, never writes to the database (D64)",
                "expected_pots (owner's typed pots in the photo) only sets count_status; boxes never change (U1, D99)"]}),
    ("d.code.scan_stub", "code", "POST /v1/scan  (stub)", "scan_stub.py", "d_api", ("stub", POST.format("/v1/scan")), "/v1/scan",
     {"outputs": ["fixture Scan JSON"], "sw": ["d.switch.cg_scan_engine"], "notes": ["fixture answers, not a model"]}),
    ("d.code.fetch_photo", "code", "storage_fetcher", "scan_engine.py", "d_api", ("engine", r"def storage_fetcher"), "storage_fetcher",
     {"outputs": ["photo bytes (<= 20 MB)"], "notes": ["reads with the caller's token (RLS), no service key"]}),
    ("d.code.open_photo", "code", "open_photo", "scan_engine.py", "d_api", ("engine", r"def open_photo"), "open_photo",
     {"outputs": ["PIL RGB, EXIF upright"]}),
    ("d.code.yolo_engine", "code", "YoloEngine.detect", "scan_engine.py", "d_api", ("engine", r"def detect\(self, image: Image\.Image\)"), "YoloEngine.detect",
     {"outputs": ["canopies[Det]", "leaves[Box] | None"], "sw": ["d.switch.cg_models_dir", "d.switch.scan_finder", "d.switch.scan_leaf_count"]}),
    ("d.code.read_manifest", "code", "read_manifest", "scan_engine.py", "d_api", ("engine", r"def read_manifest"), "read_manifest",
     {"notes": ["checks the weights of the models in use against manifest sha256 at start-up",
                "D127 deploy prep: Cloud Run image (api/Dockerfile, deploy/cloudrun/) ships plant finder + shape models only; not deployed yet"]}),
    ("d.model.canopy_v14_copy", "model", "Canopy detector v14", "canopy_detector_v14/last.pt (copy)", "d_api",
     ("engine", r'canopies = self\._run\(role, image\)'), "role canopy", {"weights": f"{D_MODELS}/canopy_detector_v14/last.pt",
      "twin": "canopy_detector_v14"}),
    ("d.model.leaf_v14_copy", "model", "Leaf box detector v14", "leaf_box_detector_v14/last.pt (copy)", "d_api",
     ("engine", r'leaves = \[d\.box for d in self\._run\("leaf", image\)\]'), "role leaf", {"weights": f"{D_MODELS}/leaf_box_detector_v14/last.pt",
      "twin": "leaf_box_detector_v14"}),
    ("d.code.build_scan", "code", "build_scan", "scan_engine.py", "d_api", ("engine", r"def build_scan"), "build_scan",
     {"outputs": ["items[]", "missing_now", "grid_trusted"],
      "notes": ["D106: grid optional; the web sends none, so no slots and no matching — missing_now, grid_trusted, row/slot deprecated",'crop_type always "other", crop_prob always null in code (no crop classifier)', "pot_box null for every item (no pot model)"]}),
    ("d.code.shapes_call", "code", "shapes  (HTTP)", "supabase-store.ts", "d_web", ("store", r"async shapes\(scanId: string"), "SupabaseStore.shapes",
     {"outputs": ["shape_top3", "shape_auto", "shape_status"], "notes": ["D111: shape step right after the finder; a failed call never stops the registration"]}),
    ("d.code.shapes_route", "code", "POST /v1/scan/{scan_id}/shapes", "scan_engine.py", "d_api", ("engine", r'@app\.post\("/v1/scan/\{scan_id\}/shapes"\)'), "/v1/scan/{scan_id}/shapes",
     {"outputs": ["items[].shape_top3", "items[].shape_auto", "shape_model", "shape_status"],
      "notes": ["D111 / D118: probe (manifest role shape_probe) + BioCLIP 2 (role shape_embed), every file sha256-checked, local files only; missing or wrong -> shape_status model_missing, shapes null"]}),
    ("c.code.shape_suggest", "code", "ShapeSuggester.suggest", "shape_suggest.py", "c_app", ("shape_suggest", r"class ShapeSuggester"), "ShapeSuggester",
     {"notes": ["shared with D through HOMEFARM_C_PATH; crop = finder box as it is; auto shape at score >= 0.5 (C50)"]}),
    ("d.code.apply_scan", "code", "applyScan", "logic.ts", "d_web", ("logic", r"export function applyScan"), "applyScan", {}),
    ("d.code.save_state", "code", "save  (rpc)", "supabase-store.ts", "d_web", ("store", r'rpc\("save_shelf_state"'), "SupabaseStore.save", {}),
    ("d.store.save_shelf_state", "store", "save_shelf_state()", "Postgres function", "d_db", ("state_sql", r"create or replace function public\.save_shelf_state"), None, {}),
    ("d.store.scans", "store", "scans table", "public.scans", "d_db", ("core_sql", r"create table public\.scans"), None, {}),
    ("d.store.plants", "store", "plants table", "public.plants", "d_db", ("core_sql", r"create table public\.plants"), None, {}),
    ("d.store.corrections", "store", "corrections table", "public.corrections", "d_db", ("core_sql", r"create table public\.corrections"), None, {}),
    ("d.store.leaves", "store", "leaves table", "public.leaves", "d_db", ("core_sql", r"create table public\.leaves"), None, {}),
    ("d.store.observations", "store", "observations table", "public.observations", "d_db", ("core_sql", r"create table public\.observations"), None, {}),
    ("d.store.analysis_inputs", "store", "analysis_inputs table", "public.analysis_inputs", "d_db", ("core_sql", r"create table public\.analysis_inputs"), None, {}),
    ("d.code.mark_photo", "code", "markPhoto", "supabase-store.ts", "d_web", ("store", r"async markPhoto\("), "SupabaseStore.markPhoto", {}),
    ("d.output.scan_result", "output", "scans.result", "Scan JSON", "d_db", ("contract", r"export interface ScanItem"), None, {"fields": "contract"}),
    ("d.output.photo_status", "output", "photos row", "analysis_status, scan_id", "d_db", ("core_sql", r"analysis_status text not null"), None,
     {"outputs": ["photos.analysis_status (pending/done/failed)", "photos.scan_id", "photos.storage_path"]}),
    ("d.output.plants_rows", "output", "plants rows", "public.plants", "d_db", ("store", r'"id,workbench_id,name,crop_group,crop_name,crop_name_source,shape_key'), None,
     {"outputs": ["plants.crop_group", "plants.crop_name", "plants.shape_key", "plants.plant_status", "plants.place_row", "plants.place_slot", "plants.status", "plants.registered_by", "plants.created_by_scan"]}),
    ("d.code.watering_ts", "code", "watering.ts", "port of watering.py", "d_web", ("watering_ts", r"A port of homefarm\.C"), "recommend",
     {"notes": ["used by the records screens, not by the scan path"]}),

    # ---------------------------------------------------------------- C: alocasia-farm app (FastAPI, farm.db)
    ("c.input.photo", "input", "Photo upload", "alocasia-farm UI", "c_app", ("main", POST.format("/api/plants")), "multipart file", {"outputs": ["file", "crop", "mode"]}),
    ("c.code.api_plants_add", "code", "POST /api/plants", "main.py", "c_app", ("main", POST.format("/api/plants")), "/api/plants", {}),
    ("c.code.api_reanalyze", "code", "POST …/reanalyze", "main.py", "c_app", ("main", POST.format(r"/api/plants/\{pid\}/reanalyze")), "/api/plants/{pid}/reanalyze", {}),
    ("c.code.api_rescan", "code", "POST …/rescan", "main.py", "c_app", ("main", POST.format(r"/api/plants/\{pid\}/rescan")), "/api/plants/{pid}/rescan", {}),
    ("c.code.api_scan", "code", "POST /api/scan", "main.py", "c_app", ("main", POST.format("/api/scan")), "/api/scan",
     {"notes": ["registers / updates plants at once; no preview-only mode (D decisions O10)"]}),
    ("c.code.api_scan_multi", "code", "POST /api/scan-multi", "main.py", "c_app", ("main", POST.format("/api/scan-multi")), "/api/scan-multi", {}),
    ("c.code.ext_analyze", "code", "homefarm_ext.analyze", "homefarm_ext.py", "c_app", ("ext", r"def analyze\(raw: bytes, crop"), "analyze", {}),
    ("c.code.analyze_file", "code", "analyze_photo (shared)", "phone_analysis/measure/photo.py", "c_app", ("c_photo", r"def analyze_photo\("), "analyze_photo",
     {"notes": ["moved from alocasia-farm main._analyze_file (R1 WP1); the old app and the D server call it"]}),
    ("c.code.detect_boxes", "code", "detect_boxes (shared)", "phone_analysis/measure/photo.py", "c_app", ("c_photo", r"def detect_boxes\("), "detect_boxes", {}),
    ("c.code.providers_select", "code", "providers.select()", "providers/__init__.py", "c_app", ("prov", r"def select\(\) ->"), "select",
     {"sw": ["c.switch.farm_engine", "c.switch.roboflow_key"], "notes": ["order: FARM_ENGINE=phone_analysis -> Roboflow workflow -> Roboflow model -> local .pt -> demo"]}),
    ("c.code.local_v14", "code", "LocalV14Detector", "phone_analysis/measure/v14.py", "c_app", ("pa", r"class LocalV14Detector"), "LocalV14Detector",
     {"sw": ["c.switch.farm_leaf_dup_rule"]}),
    ("c.code.yolo_box", "code", "YoloBox", "phone_analysis/providers/yolo_box.py", "c_app", ("yolo_box", r"class YoloBox"), "YoloBox",
     {"notes": ["refuses models not in registry.json or with a different sha256"]}),
    ("c.model.canopy_v14", "model", "Canopy detector v14", "canopy_detector_v14", "c_app", ("pa", r'FARM_CANOPY_MODEL", "canopy_detector_v14"'), None,
     {"registry": "canopy_detector_v14"}),
    ("c.model.leaf_v14", "model", "Leaf box detector v14", "leaf_box_detector_v14", "c_app", ("pa", r'FARM_LEAF_MODEL", "leaf_box_detector_v14"'), None,
     {"registry": "leaf_box_detector_v14"}),
    ("c.code.stage_join", "code", "StageJoinDetector", "phone_analysis/measure/v14.py", "c_app", ("pa", r"class StageJoinDetector"), "StageJoinDetector",
     {"sw": ["c.switch.roboflow_key_alocasia", "c.switch.leaf_stage_provider"],
      "notes": ["R1 WP3: no key / network error / off -> values still returned, stage_status says why",
                "2026-12-09 (D114): default provider is local; weights missing or sha256 differs -> stage_status model_missing"]}),
    ("c.ext.roboflow_stage", "external_api", "Roboflow leaf-stage", "find-old-leaf-and-others", "c_app", ("pa", r'"find-old-leaf-and-others"'), "serverless workflow",
     {"sw": ["c.switch.roboflow_key_alocasia", "c.switch.leaf_stage_provider"],
      "model_doc": ("model_list", r"Roboflow 워크플로 `find-old-leaf-and-others`", "no score of ours"),
      "notes": ["optional since 2026-12-09 (D114): only with LEAF_STAGE_PROVIDER=roboflow, kept for comparison; the deployed app does not call it"]}),
    ("c.model.leaf_stage_local", "model", "Leaf-stage classifier", "ResNet-18 (runs/261203_leaf_stage_v1)", "c_app", ("pa", r"class LocalStageClassifier"), "LocalStageClassifier",
     {"sw": ["c.switch.leaf_stage_provider"], "registry": "leaf_stage_classifier_v1",
      "model_doc": ("model_list", r"잎 단계 분류기 \(ResNet-18", "macro-F1 0.732 (0.671-0.795), 175 photos 5-fold"),
      "notes": ["2026-12-09 (D114): names the stage of every local leaf box in the app (out of research_frozen for this use only)",
                "final model on all 175 photos; registered 2026-12-09 (owner yes); weights outside OneDrive, sha256 also pinned in v14.py"]}),
    ("c.ext.roboflow_legacy", "external_api", "Roboflow legacy model", "find-leaf-and-object/1", "c_app", ("prov", r'"find-leaf-and-object/1"'), None,
     {"sw": ["c.switch.roboflow_key"]}),
    ("c.model.local_yolo_fallback", "model", "Local YOLO fallback", "yolov8n.pt (MODEL_PATH)", "c_app", ("prov", r'MODEL_PATH", "yolov8n\.pt"'), None,
     {"weights": None}),
    ("c.code.demo_detector", "code", "DemoDetector", "providers/demo.py", "c_app", ("prov", r"base = DemoDetector\(\)"), None, {"notes": ["fake boxes"]}),
    ("c.code.annotate", "code", "annotate_alocasia", "homefarm_ext.py", "c_app", ("ext", r"def annotate_alocasia"), "annotate_alocasia", {}),
    ("c.code.leaf_mask", "code", "SamLeafMasker", "providers/leaf_mask.py", "c_app", ("lm", r"class SamLeafMasker"), "SamLeafMasker",
     {"sw": ["c.switch.farm_leaf_mask"]}),
    ("c.model.sam21_base_plus", "model", "SAM 2.1 hiera base+", "sam2.1_hiera_base_plus.pt", "c_app",
     ("config", r'"checkpoint": "models/sam2\.1_hiera_base_plus\.pt"'), None,
     {"weights": f"{C}/models/sam2.1_hiera_base_plus.pt", "sha_doc": ("config", r'"checkpoint_sha256": "([0-9a-f]{64})"'),
      "licence": ("organs_json", r"config\.json providers\.sam, (Apache-2\.0)"),
      "model_doc": ("model_list", r"\| SAM 2\.1 hiera base\+", "no score (proposal)"),
      "notes": ["also used by model2/mask_refine (C49): refine inside v14 leaf boxes + dense CRF (SimpleCRF), raw_extract only", "FARM_MASK_REFINE=off|inbox: on only on Kaggle (owner 2026-12-08), off on this PC and servers; not on the D server",
                "R1 (D95, O12): (a) not in the app now; (c) background proposal only after 20 human leaf masks", "hand-over: homefarm.C docs/d_handoff_leaf_mask_refine.md"]}),
    ("c.code.organ", "code", "organ.pipeline_lean", "providers/organ.py", "c_app", ("organ", r"def pipeline_lean"), "pipeline_lean", {"sw": ["c.switch.farm_organ"]}),
    ("c.code.organ_pipeline", "code", "organ_pipeline.analyze", "phone_analysis/organ_pipeline.py", "c_app", ("organ_pipeline", r"def analyze\("), "analyze",
     {"outputs": ["schema homefarm-c-organ-scan-1"]}),
    ("c.model.depth_v2_small", "model", "Depth Anything V2 Small", "depth-anything/Depth-Anything-V2-Small-hf", "c_app",
     ("organs_json", r"Depth-Anything-V2-Small-hf"), None,
     {"weights": None, "licence": ("organs_json", r'"licence": "(Apache-2\.0)", "output": "relative_inverse_depth"'),
      "notes": ["HF cache, fixed revision; sha256 not recorded in code"],
      "model_doc": ("model_list", r"\| Depth Anything V2 Small", "no score (proposal, relative values)")}),
    ("c.code.truss", "code", "truss count (tomato)", "homefarm_ext.py", "c_app", ("ext", r"_truss\.TrussV4Detector\(\)\.detect_bytes"), "analyze_tomato",
     {"notes": ["runs only when the plant crop is tomato"]}),
    ("c.ext.roboflow_truss_v4", "external_api", "Roboflow truss v4", "tomato_top_nonboard v4", "c_app", ("truss", r"TRUSS_V4_ENDPOINT"), None,
     {"sw": ["c.switch.roboflow_key"]}),
    ("c.code.raw_extract_submit", "code", "raw_extract.submit", "providers/raw_extract.py", "c_app", ("raw", r"def submit\(raw: bytes\)"), "submit",
     {"sw": ["c.switch.farm_raw_extract", "c.switch.farm_raw_extract_tier", "c.switch.farm_raw_extract_dir"],
      "notes": ["background queue; one subprocess per photo"]}),
    ("c.code.save_state", "code", "save_state", "main.py", "c_app", ("main", r"def save_state\(\) -> None"), "save_state", {}),
    ("c.store.farm_db", "store", "farm.db", "FARM_DB (JSON state)", "c_app", ("main", r'FARM_DB", "farm\.db"'), None, {}),
    ("c.output.plant_json", "output", "Plant JSON (C app)", "GET /api/plants", "c_app", ("main", r'@app\.get\("/api/plants"\)'), "/api/plants", {"fields": "c"}),
    ("c.code.watering_py", "code", "watering.py", "alocasia-farm", "c_app", ("watering_py", r'WATER_PROFILE", "water_profile\.json"'), None, {}),

    # ---------------------------------------------------------------- C side tracks (model2 raw_extract, model1)
    ("c.code.raw_extract_batch", "code", "raw_extract batch", "model2/raw_extract/batch.py", "c_side", ("batch", r"from raw_extract import dryrun as D, extract as X"), "batch.py",
     {"track": "side"}),
    ("c.code.raw_extract_models", "code", "Models() loader", "model2/raw_extract/extract.py", "c_side", ("extract", r"^class Models:"), "Models",
     {"track": "side"}),
    ("c.model.k2_petiole", "model", "K2 petiole keypoints", "YOLO11s-pose final.pt", "c_side", ("extract", r"^K2_WEIGHTS = Path"), None,
     {"track": "side", "weights": "C:/homefarm_data/homefarm_c_work/petiole_kp/output/out/weights/final.pt",
      "model_doc": ("model_list", r"잎자루 점 모델 K2", "point mAP50 mean 0.36 (0.13-0.56), 53 photos 5-fold")}),
    ("c.model.g4_petiole_line", "model", "G4 petiole line U-Net", "organ_g4r3 final.pt", "c_side", ("extract", r"^G4_WEIGHTS = Path"), None,
     {"track": "side", "weights": "C:/homefarm_data/homefarm_c_work/organ_g4r3/output/final.pt",
      "licence": ("extract", r"(own code; encoder torchvision ResNet-34 \(BSD-3-Clause\))"),
      "model_doc": ("model_list", r"G4 잎자루 선 모델", "round 2: model found 20 % of final lines")}),
    ("c.model.dinov2_small", "model", "DINOv2 small", "facebook/dinov2-small", "c_side", ("extract", r'^DINO = \{"id": "facebook/dinov2-small"'), None,
     {"track": "side", "weights": None, "notes": ["HF cache, fixed revision; loaded only for tier extended"]}),
    ("c.store.raw_extract_dir", "store", "raw_extract job folders", "FARM_RAW_EXTRACT_DIR", "c_side", ("raw", r"FARM_RAW_EXTRACT_DIR\s+where job folders go"), None,
     {"track": "side"}),
    ("c.output.raw_record", "output", "raw_extract record", "record JSON + arrays", "c_side", ("extract", r"^def extract\(path, models"), None,
     {"track": "side", "outputs": ["record JSON (schema model2/raw_extract.schema.json)", "array files (npz)"]}),
    ("c.code.bioclip_notebook", "code", "Shape suggester export (C50)", "Kaggle notebook run.py", "c_side", ("bioclip", r'^MODEL_ID, AUTO_CUT, TRAIN_PER_SHAPE = "hf-hub:imageomics/bioclip-2"'), "run.py",
     {"track": "side", "outputs": ["shape_probe.npz", "shape_suggester.json"],
      "notes": ["runs on Kaggle (installs open_clip there); version 4 (CPU) finished 2026-12-09, its shape_probe.npz is what the D server loads",
                "wild iNaturalist photos excluded (owner 2026-12-08); auto shape when top-1 >= 0.5, else top 3"]}),
    ("c.model.bioclip2", "model", "BioCLIP 2 + shape probe", "imageomics/bioclip-2 + logistic regression", "c_side", ("bioclip", r'^MODEL_ID, AUTO_CUT, TRAIN_PER_SHAPE = "hf-hub:imageomics/bioclip-2"'), None,
     {"track": "side", "registry": "shape_probe_v2", "licence": ("bioclip", r'"model_licence": "(MIT)"'),
      "notes": ["C50 shape suggester: suggests one of 18 shapes (all in the web's 20 3D shapes) per finder box at registration",
                "D118: BioCLIP 2 (registry bioclip2, rev 2957b322, 1.7 GB) is read from local files only (manifest role shape_embed), never downloaded by the server",
                "D119: probe v2 (captive photos only): owner crops top-1 972/1016, auto at 0.5 956, auto and wrong 9; iNat captive test 6398/6659",
                "both registered 2026-12-10 (owner yes); Mendeley not checked yet; no number yet on boxes cut from shelf photos",
                "laptop CPU: about 1.1-1.6 s per box, about 2.5 GB RAM (peak 4 GB at load)"]}),

    # ---------------------------------------------------------------- C: other (registered / documented, not on any app path)
    ("c.code.h2_tools", "code", "label proposal tools", "phone_analysis/propose.py", "c_tools", ("propose", r"h2_tomato"), "propose.py", {}),
    ("c.model.h2_tomato", "model", "H2 tomato leaflets", "M1 YOLO11s-seg + SAM 2.1 tiny v5", "c_tools", ("h2", r"def m1_detect"), None,
     {"registry": "h2_tomato", "model_doc": ("model_list", r"`h2_tomato` \(M1", "unscored on phone photos")}),
    ("c.model.plant_finder_v1", "model", "Plant finder v1", "YOLO11s, one class canopy", "c_side", ("plant_finder", r'^INIT = "coco_yolo11s"'), None,
     {"track": "side", "registry": "plant_finder_v1",
      "notes": ["C52: Roboflow Plant detection model v1 (854 photos, CC BY 4.0, commercial_ok unknown) + 140 v14 Alocasia photos",
                "step 1 of the C51 flow: boxes every plant -> shape suggestion per box -> measurement model per shape",
                "boxes often include the pot (17/30 sample); v14 canopy boxes do not",
                "registered 2026-12-09 (owner yes) and in the D models manifest (role plant_finder)",
                "D116: the D scan server's default finder (SCAN_FINDER=plant_finder; v14 by switch). Boxes only find plants; size only from W-P v14 canopy",
                "owner photo (14 pots): 12 boxes, overlapping boxes and a missed fern cluster",
                "open (owner): conf / iou / max_det are named placeholders"]}),
    ("c.model.leaf_box_v2", "model", "Leaf box detector v2", "v2_final.pt", "c_tools", ("model_list", r"\| 잎 상자 탐지기 v2"), None,
     {"doc_only": True, "weights": None, "model_doc": ("model_list", r"\| 잎 상자 탐지기 v2", "AP50-95 0.527 ± 0.066 (v1 retrained 0.514)")}),
]

# D110: the W-P (one plant photo) path. Hidden in the registration release, not deleted.
HIDDEN_IN_REGISTRATION = ["d.input.plant_photo", "d.code.measure_call", "d.code.measure_route", "c.model.sam21_base_plus",
                          "c.ext.roboflow_stage"]

# switch: id, name, repo, (file, regex with the default in group 1, or None = unset)
SWITCHES = [
    ("d.switch.cg_scan_engine", "CG_SCAN_ENGINE", "D", ("run_server", r'os\.environ\.get\("CG_SCAN_ENGINE", "(\w*)"\)')),
    ("d.switch.cg_models_dir", "CG_MODELS_DIR", "D", ("run_server", r'os\.environ\.get\("CG_MODELS_DIR"\)()')),
    ("d.switch.scan_finder", "SCAN_FINDER", "D", ("run_server", r'os\.environ\.get\("SCAN_FINDER", "(\w*)"\)')),
    ("d.switch.scan_leaf_count", "SCAN_LEAF_COUNT", "D", ("run_server", r'os\.environ\.get\("SCAN_LEAF_COUNT", "(\w*)"')),
    ("d.switch.cg_release", "CG_RELEASE", "D", ("run_server", r'os\.environ\.get\("CG_RELEASE", "(\w*)"\)')),
    ("d.switch.release_web", "NEXT_PUBLIC_RELEASE", "D", ("release_ts", r'value === "registration" \? "registration" : "(\w+)"')),
    ("d.switch.measure_url", "NEXT_PUBLIC_MEASURE_URL", "D", ("records", r'process\.env\.NEXT_PUBLIC_MEASURE_URL \?\? "(.*?)"')),
    ("d.switch.analysis_url", "NEXT_PUBLIC_ANALYSIS_URL", "D", ("store", r'process\.env\.NEXT_PUBLIC_ANALYSIS_URL \?\? "(.*?)"')),
    ("c.switch.farm_engine", "FARM_ENGINE", "C", ("prov", r'os\.environ\.get\("FARM_ENGINE", "(.*?)"\)')),
    ("c.switch.farm_leaf_mask", "FARM_LEAF_MASK", "C", ("lm", r"FARM_LEAF_MASK=sam\|off \(default (\w+)\)")),
    ("c.switch.farm_organ", "FARM_ORGAN", "C", ("organ", r"FARM_ORGAN=on\|off \(default (\w+)\)")),
    ("c.switch.farm_raw_extract", "FARM_RAW_EXTRACT", "C", ("raw", r"FARM_RAW_EXTRACT=on\|off\s+default (\w+)")),
    ("c.switch.farm_raw_extract_tier", "FARM_RAW_EXTRACT_TIER", "C", ("raw", r"FARM_RAW_EXTRACT_TIER=core\|extended default (\w+)")),
    ("c.switch.farm_raw_extract_dir", "FARM_RAW_EXTRACT_DIR", "C", ("raw", r"FARM_RAW_EXTRACT_DIR\s+where job folders go \(default (\w+)")),
    ("c.switch.farm_leaf_dup_rule", "FARM_LEAF_DUP_RULE", "C", ("pa", r'os\.environ\.get\("FARM_LEAF_DUP_RULE", "(\w+)"\)')),
    ("c.switch.leaf_stage_provider", "LEAF_STAGE_PROVIDER", "C", ("pa", r'os\.environ\.get\(PROVIDER_ENV, "(\w+)"\)')),
    ("c.switch.roboflow_key_alocasia", "ROBOFLOW_API_KEY_ALOCASIA", "C", ("pa", r'STAGE_KEY_ENV = "ROBOFLOW_API_KEY_ALOCASIA"()')),
    ("c.switch.roboflow_key", "ROBOFLOW_API_KEY", "C", ("prov", r'os\.environ\.get\("ROBOFLOW_API_KEY", ""\)()')),
]

# edge: from, to, data, evidence [(file, regex[, after])], options
EDGES = [
    # D per-plant measurement path (W-P P1, D79)
    ("d.input.plant_photo", "d.code.add_photo", ["file", "plant_id", "taken_on"], [("records", r"await this\.addPhoto\(id, input\.greenhouse_id")], {}),
    ("d.code.add_photo", "d.code.prepare_photo", ["photo Blob"], [("records", r"prepared = await preparePhoto\(file\)")], {}),
    ("d.code.add_photo", "d.store.photos", ["id", "kind=plant", "storage_path", "plant_id", "taken_on"],
     [("records", r'from\("photos"\)\.insert\(\{', r"private async addPhoto")], {}),
    ("d.code.add_photo", "d.code.measure_call", ["photo id", "path", "plant_id", "taken_on"], [("records", r"measurePlantPhoto\(this\.supabase")], {}),
    ("d.code.measure_call", "d.code.measure_route", ["photo_path", "plant_id", "Bearer token"], [("measure_ts", r"/v1/measure`")],
     {"gate": ("d.switch.measure_url", "set")}),
    ("d.store.bucket_photos", "d.code.measure_route", ["photo bytes (caller's token)"], [("engine", r"raw = fetch_photo\(body\.photo_path")], {}),
    ("d.code.measure_route", "c.code.analyze_file", ["raw bytes"], [("measure_route", r"self\.photo\.analyze_photo\(raw")], {}),
    ("d.code.measure_route", "d.code.measure_call", ["measured", "engine", "limits", "stage_status"], [("engine", r"return svc\.response\(")], {}),
    ("d.store.bucket_photos", "c.code.measure_route", ["photo bytes (caller's token)"], [("measure_py", r"def storage_fetch\(")], {}),
    ("c.code.measure_route", "c.code.analyze_file", ["raw bytes"], [("measure_py", r"main_module\._analyze_file\(raw\)")], {}),
    ("d.code.measure_call", "d.store.observations", ["plant_id", "on_date", "src=analyze", "engine", "model_name", "model_version", "measured", "photo_id"],
     [("measure_ts", r'from\("observations"\)\.insert\(')], {}),
    ("d.code.measure_call", "d.store.photos", ["analysis_status"], [("measure_ts", r'from\("photos"\)\.update\(')], {}),
    # D app path
    ("d.input.photo", "d.code.start_scan", ["photo Blob", "expected_pots (optional)"], [("scan_new", r"scanInto\(getRepository\(\), greenhouseId, photo, parsePots\(pots\), old\)")], {}),
    ("d.code.start_scan", "d.code.upload_scan_photo", ["greenhouseId", "photo"], [("backend", r"this\.store\.uploadScanPhoto\(greenhouseId, photo\)")], {}),
    ("d.code.upload_scan_photo", "d.code.prepare_photo", ["photo Blob"], [("store", r"const prepared = await preparePhoto\(photo\)", r"async uploadScanPhoto")], {}),
    ("d.code.prepare_photo", "d.store.bucket_photos", ["jpeg blob", "path"], [("store", r"storage\.from\(BUCKET\)\.upload\(path, prepared\.blob", r"async uploadScanPhoto")], {}),
    ("d.code.upload_scan_photo", "d.store.photos", ["id", "workbench_id", "kind=scan", "storage_path", "width", "height", "analysis_status=pending"],
     [("store", r'from\("photos"\)\.insert\(\{', r"async uploadScanPhoto")], {}),
    ("d.code.start_scan", "d.code.analyze", ["shelf_id", "photo_path", "plants[]", "scan_index", "grid", "expected_pots"], [("backend", r"answer = await this\.store\.analyze\(request\)")], {}),
    ("d.code.analyze", "d.code.scan_route", ["EngineRequest JSON", "Authorization: Bearer"],
     [("store", r"/v1/scan`"), ("engine", POST.format("/v1/scan"))], {"gate": ("d.switch.cg_scan_engine", "real")}),
    ("d.code.analyze", "d.code.scan_stub", ["ScanRequest JSON"], [("store", r"/v1/scan`"), ("run_server", r'if kind == "stub":')],
     {"gate": ("d.switch.cg_scan_engine", "stub")}),
    ("d.code.scan_route", "d.code.fetch_photo", ["photo_path", "token"], [("engine", r"image = open_photo\(fetch_photo\(body\.photo_path")], {}),
    ("d.store.bucket_photos", "d.code.fetch_photo", ["photo bytes"], [("engine", r"/storage/v1/object/authenticated/\{BUCKET\}/\{path\}")], {}),
    ("d.code.fetch_photo", "d.code.open_photo", ["photo bytes"], [("engine", r"image = open_photo\(fetch_photo\(")], {}),
    ("d.code.open_photo", "d.code.yolo_engine", ["PIL RGB image"], [("engine", r"canopies, leaves = engine\.detect\(image, finder\)")], {"gate": ("d.switch.cg_models_dir", "set")}),
    ("d.code.yolo_engine", "d.code.read_manifest", ["CG_MODELS_DIR"], [("engine", r"self\.entries = read_manifest\(models_dir")], {"gate": ("d.switch.cg_models_dir", "set")}),
    ("d.code.yolo_engine", "d.model.canopy_v14_copy", ["image", "conf", "imgsz"], [("engine", r'canopies = self\._run\(role, image\)')], {}),
    ("d.code.yolo_engine", "c.model.plant_finder_v1", ["image", "conf", "iou", "max_det", "imgsz"], [("engine", r"self\.finder, self\.finder_role = finder")],
     {"gate": ("d.switch.scan_finder", "plant_finder")}),
    ("c.model.plant_finder_v1", "d.code.build_scan", ["plant boxes", "conf"], [("engine", r"items, missing, trusted = build_scan\(canopies, leaves")],
     {"gate": ("d.switch.scan_finder", "plant_finder")}),
    ("d.code.start_scan", "d.code.shapes_call", ["scan_id", "photo_path", "boxes"], [("backend", r"\.shapes\(answer\.scan_id, saved\.path, boxes\)")], {}),
    ("d.code.shapes_call", "d.code.shapes_route", ["photo_path", "items[{item_id, box}]", "Bearer token"], [("store", r"/shapes`")], {"gate": ("d.switch.analysis_url", "set")}),
    ("d.code.shapes_route", "c.code.shape_suggest", ["PIL image", "boxes"], [("shape_route", r"from phone_analysis\.shape_suggest import ShapeSuggester")], {}),
    ("c.code.shape_suggest", "c.model.bioclip2", ["box crops"], [("shape_suggest", r"open_clip\.create_model_and_transforms\(f.local-dir:")], {}),
    ("c.model.bioclip2", "d.code.shapes_call", ["shape_top3", "shape_auto"], [("shape_suggest", r"def softmax_top"), ("shape_route", r'"shape_status": "ok"')], {}),
    ("d.code.shapes_call", "d.code.apply_scan", ["scan items + shape suggestions"], [("backend", r"answer = withShapes\(answer, shapes\)")], {}),
    ("d.code.yolo_engine", "d.model.leaf_v14_copy", ["image", "conf", "imgsz"], [("engine", r'self\._run\("leaf", image\)')], {}),
    ("d.model.canopy_v14_copy", "d.code.build_scan", ["canopy boxes", "conf"], [("engine", r"items, missing, trusted = build_scan\(canopies, leaves")], {}),
    ("d.model.leaf_v14_copy", "d.code.build_scan", ["leaf boxes"], [("engine", r"items, missing, trusted = build_scan\(canopies, leaves")], {}),
    ("d.code.build_scan", "d.code.apply_scan", ["Scan JSON: items[]", "missing_now", "grid_trusted", "engine"],
     [("engine", r'"items": items,'), ("backend", r"applyScan\(s, greenhouseId, \{ \.\.\.answer")], {}),
    ("d.code.scan_stub", "d.code.apply_scan", ["fixture Scan JSON"], [("stub", r"FIXTURE_PATH = "), ("backend", r"applyScan\(s, greenhouseId, \{ \.\.\.answer")],
     {"gate": ("d.switch.cg_scan_engine", "stub")}),
    ("d.code.apply_scan", "d.code.save_state", ["scans", "plants", "actions", "versions"], [("store", r"p_scans: change\.scans\.map\(scanRow\)")], {}),
    ("d.code.save_state", "d.store.save_shelf_state", ["p_scans", "p_plants", "p_deleted_plants", "p_actions", "p_versions"], [("store", r'rpc\("save_shelf_state"')], {}),
    ("d.store.save_shelf_state", "d.store.scans", ["result", "items_state", "missing", "snapshot"], [("state_sql", r"insert into public\.scans")], {}),
    ("d.store.save_shelf_state", "d.store.plants", ["name", "crop (old, derived)", "crop_group", "crop_name", "shape_key", "plant_status", "place_row (deprecated, D106)", "place_slot (deprecated, D106)", "status"], [("state_sql", r"insert into public\.plants")], {}),
    ("d.input.place_picker", "d.code.start_scan", ["greenhouseId"], [("scan_new", r"scanInto\(getRepository\(\), greenhouseId, photo")], {}),
    ("d.input.move_button", "d.code.move_plants", ["plantIds", "to"], [("gview", r"getRepository\(\)\.movePlants\(ids, to\)")], {}),
    ("d.code.move_plants", "d.store.move_plants", ["p_plant_ids", "p_to_workbench"], [("store", r'rpc\("move_plants"')], {}),
    ("d.store.move_plants", "d.store.plants", ["workbench_id", "placed_at", "place_row = null", "place_slot = null"], [("place_flow_sql", r"placed_at = now\(\)")], {}),
    ("d.store.plants", "d.code.auto_layout", ["created_at", "placed_at", "canopy_cm (W-P)"], [("store", r"placed_at: \(r\.placed_at"), ("layout", r"export function placeOrder")], {}),
    ("d.store.save_shelf_state", "d.store.corrections", ["field", "original_value", "corrected_value"], [("state_sql", r"insert into public\.corrections")], {}),
    ("d.code.start_scan", "d.code.mark_photo", ["photoId", "done|failed", "scanId"], [("backend", r'this\.store\.markPhoto\(saved\.photoId, "done", scanId\)')], {}),
    ("d.code.mark_photo", "d.store.photos", ["analysis_status", "scan_id"], [("store", r'from\("photos"\)\.update\(patch\)')], {}),
    ("d.store.scans", "d.output.scan_result", ["result (Scan JSON)"], [("store", r"result: r\.scan,")], {}),
    ("d.store.photos", "d.output.photo_status", ["analysis_status", "scan_id"], [("core_sql", r"analysis_status text not null")], {}),
    ("d.store.plants", "d.output.plants_rows", ["plant columns"], [("store", r'"id,workbench_id,name,crop_group,crop_name,crop_name_source,shape_key')], {}),
    # D <-> C links that exist
    ("c.model.canopy_v14", "d.model.canopy_v14_copy", ["weights file (copy)"], [("d_manifest", r"Copied from homefarm\.C")], {"kind": "copy", "sha_pair": "canopy"}),
    ("c.model.leaf_v14", "d.model.leaf_v14_copy", ["weights file (copy)"], [("d_manifest", r"Copied from homefarm\.C")], {"kind": "copy", "sha_pair": "leaf"}),
    ("c.code.watering_py", "d.code.watering_ts", ["profile_interval, own_intervals, plan_interval (re-written in TS)"],
     [("watering_ts", r"A port of homefarm\.C"), ("watering_test", r"homefarm\.C/alocasiafarm/alocasia-farm/watering\.py")], {"kind": "port"}),
    # D <-> C links only in docs (inferred)
    ("c.code.organ_pipeline", "d.code.scan_route", ["homefarm-c-organ-scan-1 JSON (planned)"],
     [("organs_json", r"for homefarm D's plant-shelf scan registration \(D29\)"), ("stub", r"homefarm C's scan server does not exist yet")], {"doc": True}),

    # C app
    ("c.input.photo", "c.code.api_plants_add", ["file", "name", "pos", "crop"], [("main", POST.format("/api/plants"))], {}),
    ("c.input.photo", "c.code.api_reanalyze", ["file"], [("main", POST.format(r"/api/plants/\{pid\}/reanalyze"))], {}),
    ("c.input.photo", "c.code.api_scan", ["file", "mode"], [("main", POST.format("/api/scan"))], {}),
    ("c.input.photo", "c.code.api_scan_multi", ["files"], [("main", POST.format("/api/scan-multi"))], {}),
    ("c.store.farm_db", "c.code.api_rescan", ["kept original photo"], [("main", r"homefarm_ext\.analyze\(read_photo\(rel\)")], {}),
    ("c.code.api_plants_add", "c.code.ext_analyze", ["raw bytes", "crop"], [("main", r"metrics = homefarm_ext\.analyze\(raw, crop, _analyze_file\)")], {}),
    ("c.code.api_reanalyze", "c.code.ext_analyze", ["raw bytes"], [("main", r"metrics = homefarm_ext\.analyze\(raw, None, _analyze_file, PLANTS\[pid\]\)")], {}),
    ("c.code.api_rescan", "c.code.ext_analyze", ["raw bytes"], [("main", r"homefarm_ext\.analyze\(read_photo\(rel\)")], {}),
    ("c.code.ext_analyze", "c.code.analyze_file", ["raw bytes"], [("ext", r"analyze_tomato\(raw, plant\) if tomato else analyze_alocasia\(raw\)")], {}),
    ("c.code.ext_analyze", "c.code.truss", ["raw bytes (tomato)"], [("ext", r"analyze_tomato\(raw, plant\) if tomato")], {}),
    ("c.code.truss", "c.ext.roboflow_truss_v4", ["image (base64)"], [("ext", r"_truss\.TrussV4Detector\(\)\.detect_bytes")], {"gate": ("c.switch.roboflow_key", "set")}),
    ("c.code.ext_analyze", "c.code.raw_extract_submit", ["raw bytes"], [("ext", r'metrics\["raw_extract"\] = _raw\.submit\(raw\)')],
     {"gate": ("c.switch.farm_raw_extract", "on")}),
    ("c.code.analyze_file", "c.code.detect_boxes", ["PIL image"], [("c_photo", r"boxes_top, img_area = detect\(image\)")], {}),
    ("c.code.api_scan", "c.code.detect_boxes", ["PIL image"], [("main", r"boxes, img_area = detect_boxes\(image\)", POST.format("/api/scan"))], {}),
    ("c.code.api_scan_multi", "c.code.detect_boxes", ["PIL image"], [("main", r"boxes, img_area = detect_boxes\(image\)", POST.format("/api/scan-multi"))], {}),
    ("c.code.detect_boxes", "c.code.providers_select", ["image -> DETECT_TOP"], [("main", r"_photo\.detect_boxes\(image, detector or DETECT_TOP"),
                                                                                 ("main", r"DETECT_TOP, DETECT_STAGE = providers\.select\(\)")], {}),
    ("c.code.providers_select", "c.code.local_v14", ["image"], [("prov", r"return phone_analysis\.select\(_enhance\)")], {"gate": ("c.switch.farm_engine", "phone_analysis")}),
    ("c.code.providers_select", "c.ext.roboflow_legacy", ["image"], [("prov", r"ModelDetector\(api_key, top_id\)")], {"gate": ("c.switch.roboflow_key", "set")}),
    ("c.code.providers_select", "c.model.local_yolo_fallback", ["image"], [("prov", r"LocalYoloDetector\(model_path\)")], {}),
    ("c.code.providers_select", "c.code.demo_detector", ["image"], [("prov", r"base = DemoDetector\(\)")], {}),
    ("c.code.local_v14", "c.code.yolo_box", ["image"], [("pa", r"from phone_analysis\.providers\.yolo_box import YoloBox")], {}),
    ("c.code.yolo_box", "c.model.canopy_v14", ["image", "imgsz 1024"], [("yolo_box", r'REGISTRY = REPO_ROOT / "models" / "registry\.json"'),
                                                                         ("pa", r'FARM_CANOPY_MODEL", "canopy_detector_v14"')], {}),
    ("c.code.yolo_box", "c.model.leaf_v14", ["image", "imgsz 1280"], [("yolo_box", r'REGISTRY = REPO_ROOT / "models" / "registry\.json"'),
                                                                       ("pa", r'FARM_LEAF_MODEL", "leaf_box_detector_v14"')], {}),
    ("c.model.canopy_v14", "c.code.analyze_file", ["canopy boxes"], [("c_photo", r"boxes_top, img_area = detect\(image\)")], {}),
    ("c.model.leaf_v14", "c.code.analyze_file", ["leaf boxes"], [("c_photo", r"boxes_top, img_area = detect\(image\)")], {}),
    ("c.code.local_v14", "c.code.stage_join", ["leaf boxes"], [("measure_route", r"v14\.StageJoinDetector\(self\.local")], {}),
    ("c.code.stage_join", "c.model.leaf_stage_local", ["image", "leaf boxes"], [("pa", r'return local_stage_classifier\(\), "ok", ""')],
     {"gate": ("c.switch.leaf_stage_provider", "local")}),
    ("c.code.stage_join", "c.ext.roboflow_stage", ["image"], [("pa", r"return WorkflowDetector\(key, STAGE_WORKSPACE, STAGE_WORKFLOW\)")],
     {"gate": ("c.switch.leaf_stage_provider", "roboflow")}),
    ("c.code.analyze_file", "c.code.annotate", ["metrics", "image", "boxes_stage"], [("main", r"homefarm_ext\.annotate_alocasia\(metrics, image, boxes_stage, img_area\)")], {}),
    ("c.code.annotate", "c.code.leaf_mask", ["image", "leaf boxes"], [("ext", r"masker, why = leaf_mask\.get\(\)")], {"gate": ("c.switch.farm_leaf_mask", "sam")}),
    ("c.code.leaf_mask", "c.model.sam21_base_plus", ["image", "box prompts"], [("lm", r"from phone_analysis\.providers\.sam import load_model")], {}),
    ("c.code.ext_analyze", "c.code.organ", ["raw bytes", "canopy_px"], [("ext", r"return _org\.pipeline_lean\(raw, canopy_px\)")], {"gate": ("c.switch.farm_organ", "on")}),
    ("c.code.organ", "c.code.organ_pipeline", ["photo"], [("organ", r"from phone_analysis import common, organ_pipeline, organs")], {}),
    ("c.code.organ", "c.model.depth_v2_small", ["rgb"], [("organ", r"from phone_analysis\.providers import depth as backends")], {}),
    ("c.code.api_plants_add", "c.code.save_state", ["plant dict"], [("main", r"save_state\(\)", POST.format("/api/plants"))], {}),
    ("c.code.api_scan", "c.code.save_state", ["plants"], [("main", r"save_state\(\)", POST.format("/api/scan"))], {}),
    ("c.code.save_state", "c.store.farm_db", ["PLANTS (JSON)"], [("main", r"if not get_db_path\(\):", r"def save_state\(\) -> None")], {}),
    ("c.store.farm_db", "c.output.plant_json", ["plants[]"], [("main", r'@app\.get\("/api/plants"\)')], {}),
    # C side tracks
    ("c.code.raw_extract_submit", "c.code.raw_extract_batch", ["photo file", "--tier"], [("raw", r'"model2", "raw_extract", "batch\.py"')], {}),
    ("c.code.raw_extract_batch", "c.code.raw_extract_models", ["tier"], [("batch", r"X\.Models\(dino=")], {}),
    ("c.code.raw_extract_models", "c.model.k2_petiole", ["crop"], [("extract", r"YOLO\(str\(K2_WEIGHTS\)\)")], {}),
    ("c.code.raw_extract_models", "c.model.g4_petiole_line", ["photo, long side 1024"], [("extract", r"torch\.load\(G4_WEIGHTS")], {}),
    ("c.code.raw_extract_models", "c.model.dinov2_small", ["leaf crop"], [("extract", r"AutoModel\.from_pretrained\(DINO\[\"id\"\]"), ("batch", r'dino=a\.tier == "extended"')],
     {"gate": ("c.switch.farm_raw_extract_tier", "extended")}),
    ("c.code.raw_extract_models", "c.model.depth_v2_small", ["rgb"], [("extract", r"self\.depth = depth\.make\(")], {}),
    ("c.code.raw_extract_models", "c.code.leaf_mask", ["image", "boxes"], [("extract", r"self\.sam = leaf_mask\.SamLeafMasker\(\)")], {}),
    ("c.code.raw_extract_models", "c.code.local_v14", ["image"], [("extract", r"self\.pa, self\.det = pa, pa\.LocalV14Detector\(\)")], {}),
    ("c.code.raw_extract_models", "c.code.stage_join", ["image"], [("extract", r"stage, stage_why = models\.pa\._stage_detector\(\)")],
     {"gate": ("c.switch.roboflow_key_alocasia", "set")}),
    ("c.code.raw_extract_batch", "c.store.raw_extract_dir", ["job folder"], [("raw", r'"--out", job')], {}),
    ("c.store.raw_extract_dir", "c.output.raw_record", ["record"], [("extract", r"^def extract\(path, models")], {}),
    ("c.code.bioclip_notebook", "c.model.bioclip2", ["image"], [("bioclip", r"open_clip")], {}),
    ("c.code.h2_tools", "c.model.h2_tomato", ["photo"], [("propose", r"h2_tomato")], {}),
]

# C fields the C app writes onto a plant, checked against D code (C -> D gap)
C_FIELD_SOURCES = [("ext", r"GROWTH_EXTRA = \(([^)]*)\)"), ("ext", r'metrics\["(\w+)"\]\s*=')]


# =============================================================================== build
def at(rel: str, line: int | None) -> str:
    return f"{rel}:{line}" if line else f"{rel}:?"


def ev_list(evs):
    found, missing = [], []
    for e in evs:
        rel = F[e[0]]
        line = find(rel, e[1], e[2] if len(e) > 2 else None)
        (found if line else missing).append(at(rel, line) if line else f"{rel} /{e[1]}/")
    return found, missing


# Owner 2026-12-08 (D93): the alocasia-farm app itself is not part of the app deployment. Keep only what D calls
# (/api/v1/measure and the analysis it runs); drop the app's own routes, storage, hooks and old-path detectors.
EXCLUDE = {
    "c.input.photo", "c.code.api_plants_add", "c.code.api_reanalyze", "c.code.api_rescan", "c.code.api_scan", "c.code.api_scan_multi",
    "c.code.ext_analyze", "c.code.save_state", "c.code.truss", "c.code.watering_py", "c.code.organ", "c.code.raw_extract_submit",
    "c.output.plant_json", "c.store.farm_db", "c.ext.roboflow_truss_v4", "c.ext.roboflow_legacy", "c.model.local_yolo_fallback",
    "c.code.demo_detector", "c.switch.roboflow_key", "c.switch.farm_organ", "c.switch.farm_raw_extract", "c.switch.farm_raw_extract_dir",
}

# shelf = greenhouse shelf scan / registration (C model1, D /v1/scan); plant = per-plant analysis (C model2, /api/v1/measure)
WORKFLOW = {
    "d.model.canopy_v14_copy": "shelf", "d.model.leaf_v14_copy": "shelf", "c.model.bioclip2": "shelf",
    "c.model.canopy_v14": "both", "c.model.leaf_v14": "both", "c.model.leaf_box_v2": "both", "c.model.plant_finder_v1": "shelf",
    "c.model.sam21_base_plus": "plant", "c.model.depth_v2_small": "plant",
    "c.model.k2_petiole": "plant", "c.model.g4_petiole_line": "plant", "c.model.dinov2_small": "plant",
    "c.model.h2_tomato": "plant", "c.model.leaf_stage_local": "plant",
    "c.ext.roboflow_stage": "plant",
}


# R1 (2026-12-08) Q6: licence and commercial use per model and its training data, recorded only (no decision here).
# commercial_ok = "yes" only when the licence itself allows commercial use; otherwise "unknown" (owner decides).
# The app's use stays non-commercial.
LICENCE_FACTS = {
    "c.model.canopy_v14": ("AGPL-3.0 (ultralytics YOLO training code)", "own photos (Alocasia, 175)", "unknown"),
    "c.model.leaf_v14": ("AGPL-3.0 (ultralytics YOLO training code)", "own photos (Alocasia, 175)", "unknown"),
    "d.model.canopy_v14_copy": ("AGPL-3.0 (ultralytics YOLO training code)", "own photos (Alocasia, 175)", "unknown"),
    "d.model.leaf_v14_copy": ("AGPL-3.0 (ultralytics YOLO training code)", "own photos (Alocasia, 175)", "unknown"),
    "c.model.leaf_box_v2": ("AGPL-3.0 (ultralytics YOLO training code)", "own photos", "unknown"),
    "c.model.plant_finder_v1": ("AGPL-3.0 (ultralytics YOLO)", "Roboflow Plant detection model v1 (CC BY 4.0) + own 140", "unknown"),
    "c.model.sam21_base_plus": ("Apache-2.0", "SA-V (Meta)", "yes"),
    "c.model.depth_v2_small": ("Apache-2.0", "not recorded", "yes"),
    "c.model.bioclip2": ("MIT (BioCLIP 2); shape probe: iNaturalist cc0/cc-by photos", "TreeOfLife-200M; probe on iNaturalist captive photos (C50)", "no"),
    "c.model.dinov2_small": ("Apache-2.0", "LVD-142M (Meta)", "yes"),
    "c.model.k2_petiole": ("AGPL-3.0 (ultralytics YOLO pose)", "own photos", "unknown"),
    "c.model.g4_petiole_line": ("own code; encoder BSD-3-Clause", "own photos", "unknown"),
    "c.model.h2_tomato": ("AGPL-3.0 (ultralytics YOLO) + Apache-2.0 (SAM 2.1)", "own tomato photos", "unknown"),
    "c.model.leaf_stage_local": ("BSD-3-Clause (torchvision ResNet-18)", "own photos (Alocasia, 175)", "unknown"),
    "c.ext.roboflow_stage": ("Roboflow terms (hosted model)", "July app labels", "unknown"),
}
# R1 (2026-12-08): research only, no app work, no new runs unless the owner asks.
RESEARCH_FROZEN = {"c.model.k2_petiole", "c.model.g4_petiole_line", "c.model.depth_v2_small", "c.model.dinov2_small",
                   "c.model.h2_tomato", "c.model.leaf_box_v2"}       # leaf_stage_local left this set 2026-12-09 (D114)


def build():
    registry = json.loads(text(F["registry"]))
    reg_by_name = {e["name"]: e for e in registry}
    switches, nodes, edges = {}, [], []

    for sid, name, repo, (f, rx) in SWITCHES:
        if sid in EXCLUDE:
            continue
        line = find(F[f], rx)
        default = grab(F[f], rx) if line else None
        default = default if default != "" or name not in ("CG_MODELS_DIR",) else None
        if name in ("CG_MODELS_DIR", "ROBOFLOW_API_KEY_ALOCASIA", "ROBOFLOW_API_KEY"):
            default = None                                    # presence switch: no default value; never a key value
        switches[sid] = {"id": sid, "kind": "switch", "label": name, "source_name": "env", "repo": repo, "path": F[f], "line": line,
                         "entry": None, "group": f"{repo.lower()}_switch", "inputs": [], "outputs": [], "switches": [],
                         "notes": [f"default in code: {default!r}" if default is not None else "default: unset (presence decides)"], "_default": default}

    d_manifest = json.loads(text(F["d_manifest"]) or '{"models": []}')

    for nid, kind, label, src, group, (f, rx), entry, x in NODES:
        if nid in EXCLUDE:
            continue
        line = find(F[f], rx)
        n = {"id": nid, "kind": kind, "label": label, "source_name": src, "repo": nid[0].upper(), "path": F[f], "line": line, "entry": entry,
             "lane": "unreached", "group": group, "inputs": list(x.get("inputs", [])), "outputs": list(x.get("outputs", [])),
             "switches": [], "notes": list(x.get("notes", [])), "_track": x.get("track")}
        for sid in (s for s in x.get("sw", []) if s not in EXCLUDE):
            s = switches[sid]
            n["switches"].append({"id": sid, "name": s["label"], "default": s["_default"], "when": ""})
        if x.get("doc_only"):
            n["found_in_code"] = False
            n["notes"].append("named in docs only; no code in C or D loads it")
        if kind in ("model", "external_api"):
            n["workflow"] = WORKFLOW[nid]                     # every model says shelf scan or per-plant (C49 / D77)
            lic, data, ok = LICENCE_FACTS.get(nid, ("unknown", "unknown", "unknown"))
            n["licence"], n["dataset_licence"], n["commercial_ok"] = lic, data, ok
        if kind == "model":
            n["model"] = model_block(x, reg_by_name, d_manifest)
            if x.get("doc_only"):
                n["model"]["registered"] = False
        if x.get("fields") == "contract":
            n["outputs"] = [f"items[].{k}" for k in contract_fields("ScanItem")] + contract_fields("Scan", skip={"items"})
        if x.get("fields") == "c":
            n["outputs"] = sorted(c_fields())
        nodes.append(n)

    ids = {n["id"] for n in nodes} | set(switches)
    for frm, to, data, evs, opt in EDGES:
        if frm in EXCLUDE or to in EXCLUDE:
            continue
        assert frm in ids and to in ids, (frm, to)
        found, missing = ev_list(evs)
        verified = bool(found) and not missing and not opt.get("doc")
        e = {"from": frm, "to": to, "kind": opt.get("kind", "data"), "data": list(data), "evidence": found, "verified": verified,
             "gated_by": None, "gate_when": None}
        if missing:
            e["missing_evidence"] = missing
        if opt.get("sha_pair"):
            pair = sha_pair(opt["sha_pair"], reg_by_name, d_manifest)
            e["data"].append(f"sha256 equal: {pair}")
            e["verified"] = e["verified"] and pair == "yes"
        if opt.get("gate"):
            e["gated_by"], e["gate_when"] = opt["gate"]
        edges.append(e)

    # fill the "when" of node switches from their gated edges
    whens = {}
    for e in edges:
        if e["gated_by"]:
            whens.setdefault((e["to"], e["gated_by"]), e["gate_when"])
    for n in nodes:
        for s in n["switches"]:
            s["when"] = whens.get((n["id"], s["id"]), "set" if s["default"] is None else "on")

    # lanes
    out = {}
    for e in edges:
        if e["kind"] == "data":
            out.setdefault(e["from"], []).append(e["to"])
    entries = ["d.input.photo", "d.input.plant_photo", "d.input.place_picker", "d.input.move_button"]   # W-S, W-P, place picker and move (D106, D107)
    seen, todo = set(entries), list(entries)
    while todo:
        for t in out.get(todo.pop(), []):
            if t not in seen:
                seen.add(t)
                todo.append(t)
    for n in nodes:
        track = n.pop("_track")
        n["lane"] = "app" if n["id"] in seen else ("side_track" if track == "side" else "unreached")
        if n["id"] in RESEARCH_FROZEN:
            n["lane"] = "research_frozen"                     # R1: research only (owner direction 2026-12-08)
    by_id = {n["id"]: n for n in nodes}
    for nid in HIDDEN_IN_REGISTRATION:                         # D110: not rendered / not mounted in the early release
        by_id[nid]["notes"].append("hidden_in_registration_release")
    for s in switches.values():
        gated = [by_id[e["to"]]["lane"] for e in edges if e["gated_by"] == s["id"]] + \
                [n["lane"] for n in nodes if any(x["id"] == s["id"] for x in n["switches"])]
        s["lane"] = "app" if "app" in gated else ("side_track" if "side_track" in gated else "unreached")
        s.pop("_default")
        nodes.append(s)

    nodes.sort(key=lambda n: n["id"])
    edges.sort(key=lambda e: (e["from"], e["to"]))
    inv = {"routes": scan_routes(), "switches": scan_switches(), "weights": scan_weights(registry, d_manifest), "tables": scan_tables()}
    return {"schema": "homefarm-devmap-1", "root": "clever-green", "nodes": nodes, "edges": edges, "inventory": inv}


def reg_path(path: str) -> str:
    """A registry file path as the map writes it: inside homefarm.C unless it is absolute or starts with '..'."""
    return path if path.startswith("..") or Path(path).is_absolute() else f"{C}/{path}"


def model_block(x, reg_by_name, d_manifest):
    reg = reg_by_name.get(x.get("registry") or x.get("twin") or "")
    weights = x.get("weights")
    m = {"weights_path": None, "bytes": None, "sha256": None, "licence": "unknown", "licence_source": None,
         "registered": bool(reg) and "twin" not in x, "metric": None, "metric_source": None}
    if reg and "twin" not in x:
        final = next((f for f in reg["files"] if f["role"].startswith("final model")), reg["files"][0])
        weights = reg_path(final["path"])
        if reg.get("cv") and "macro_f1" in reg["cv"]:            # classifier entry (leaf_stage_classifier_v1)
            m["metric"] = f"cv macro-F1 {reg['cv']['macro_f1']} ({reg['cv']['folds']}-fold)"
            m["metric_source"] = at(F["registry"], find(F["registry"], r'"macro_f1": ' + re.escape(str(reg["cv"]["macro_f1"]))))
        elif reg.get("cv"):
            m["metric"] = f"cv mAP50 mean {reg['cv']['mAP50']['mean']}, AP50-95 mean {reg['cv']['AP50_95']['mean']} ({reg['cv']['folds']}-fold)"
            m["metric_source"] = at(F["registry"], find(F["registry"], r'"mean": ' + re.escape(str(reg["cv"]["mAP50"]["mean"]))))
        else:
            m["metric"] = f"status {reg.get('status')}"
            m["metric_source"] = at(F["registry"], find(F["registry"], r'"name": "' + reg["name"] + '"'))
    if x.get("twin"):
        m["metric"] = "same file as C registry entry (see copy edge)"
        m["metric_source"] = at(F["d_manifest"], find(F["d_manifest"], r'"role": "' + ("canopy" if "canopy" in x["twin"] else "leaf") + '"'))
    if weights:
        info = weight_info(weights) if not weights.startswith("..") else {"exists": False, "bytes": None, "sha256": None}
        m.update(weights_path=weights, bytes=info["bytes"], sha256=info["sha256"])
    if x.get("sha_doc"):
        doc_sha = grab(F[x["sha_doc"][0]], x["sha_doc"][1])
        m["sha_in_config"] = doc_sha
        m["sha_matches_config"] = (m["sha256"] == doc_sha) if m["sha256"] else None
        m["sha256"] = m["sha256"] or doc_sha
    if x.get("licence"):
        f, rx = x["licence"]
        lic = grab(F[f], rx)
        if lic:
            m["licence"], m["licence_source"] = lic, at(F[f], find(F[f], rx))
    if x.get("model_doc") and not m["metric"]:
        f, rx, summary = x["model_doc"]
        line = find(F[f], rx)
        if line:
            m["metric"], m["metric_source"] = summary, at(F[f], line)
    return m


def sha_pair(role, reg_by_name, d_manifest) -> str:
    reg = reg_by_name.get("canopy_detector_v14" if role == "canopy" else "leaf_box_detector_v14")
    dm = next((m for m in d_manifest.get("models", []) if m.get("role") == role), None)
    if not reg or not dm:
        return "unknown (manifest not found)"
    final = next(f for f in reg["files"] if f["role"].startswith("final model"))
    c_info = weight_info(f"{C}/{final['path']}")
    d_info = weight_info(f"{D_MODELS}/{dm['file']}")
    if not (c_info["exists"] and d_info["exists"]):
        return "unknown (file missing)"
    return "yes" if c_info["sha256"] == d_info["sha256"] == final["sha256"] else "no"


def contract_fields(iface: str, skip=frozenset()) -> list:
    t = text(F["contract"]) or ""
    m = re.search(r"export interface " + iface + r" \{(.*?)\n\}", t, re.S)
    return [k for k in re.findall(r"^\s{2}(\w+)\??:", m.group(1), re.M) if k not in skip] if m else []


def c_fields() -> set:
    out = set()
    for f, rx in C_FIELD_SOURCES:
        for g in re.findall(rx, text(F[f]) or ""):
            out |= set(re.findall(r'"(\w+)"', g)) if '"' in g else {g}
    return {k for k in out if not k.startswith("_")}


# ------------------------------------------------------------------------------- inventory scans
def code_files(rel_dir: str, exts=(".py", ".ts", ".tsx")):
    base = ROOT / rel_dir
    for p in sorted(base.rglob("*")):
        rel_parts = p.relative_to(base).parts
        if p.suffix not in exts or any(part in SKIP_DIRS for part in rel_parts) or SECRET_NAMES.search(p.name):
            continue
        if p.name.startswith("test_") or ".test." in p.name:
            continue
        yield p.relative_to(ROOT).as_posix()


CODE_DIRS = {"C": [f"{C}/alocasiafarm/alocasia-farm", f"{C}/phone_analysis", f"{C}/model2", f"{C}/model1"],
             "D": [f"{D}/api", f"{D}/web/lib", f"{D}/web/app", f"{D}/web/components"]}


def scan_routes():
    rx = re.compile(r'@app\.(get|post|put|delete)\("([^"]+)"')
    out = []
    for repo, dirs in CODE_DIRS.items():
        for d in dirs:
            for rel in code_files(d, (".py",)):
                for i, ln in enumerate(text(rel).splitlines(), 1):
                    m = rx.search(ln)
                    if m:
                        out.append({"repo": repo, "method": m.group(1).upper(), "path": m.group(2), "at": f"{rel}:{i}"})
    return out


def scan_switches():
    rxs = [re.compile(r'os\.(?:environ\.get|getenv)\(\s*"([A-Z][A-Z0-9_]+)"\s*(?:,\s*("[^"]*"|[^)]*))?\)'),
           re.compile(r'process\.env\.([A-Z][A-Z0-9_]+)(?:\s*\?\?\s*("[^"]*"))?'),
           re.compile(r'MODE_ENV(?:, TIER_ENV, DIR_ENV)? = ("[A-Z_]+"(?:, "[A-Z_]+")*)')]
    out, seen = [], set()
    for repo, dirs in CODE_DIRS.items():
        for d in dirs:
            for rel in code_files(d):
                for i, ln in enumerate(text(rel).splitlines(), 1):
                    for rx in rxs:
                        for m in rx.finditer(ln):
                            names = re.findall(r'"([A-Z_]+)"', m.group(1)) if m.group(1).startswith('"') else [m.group(1)]
                            for name in names:
                                default = m.group(2) if rx.groups > 1 and m.group(2) else None
                                if default is not None:
                                    default = default.strip().strip('"') if default.strip().startswith('"') else f"<expr> {default.strip()[:40]}"
                                if re.search(r"KEY|TOKEN|SECRET|PASSWORD", name):
                                    default = None                       # names only for credentials
                                key = (repo, name, rel)
                                if key not in seen:
                                    seen.add(key)
                                    out.append({"repo": repo, "name": name, "default": default, "at": f"{rel}:{i}"})
    return sorted(out, key=lambda s: (s["repo"], s["name"], s["at"]))


def scan_weights(registry, d_manifest):
    reg_files = {}
    for e in registry:
        for f in e["files"]:
            reg_files[reg_path(f["path"])] = (e["name"], f["role"], f["sha256"])
    paths = set(reg_files)
    paths |= {p.relative_to(ROOT).as_posix() for p in (ROOT / C / "models").rglob("*.pt")}
    paths |= {f"{D_MODELS}/{f}" for m in d_manifest.get("models", [])  # one "file", or "dir" + "files" (shape_embed, D118)
              for f in ([m["file"]] if "file" in m else [f"{m['dir']}/{n}" for n in m["files"]])}
    for f, rx in (("extract", r'^K2_WEIGHTS = Path\("([^"]+)"\)'), ("extract", r'^G4_WEIGHTS = Path\("([^"]+)"\)')):
        p = re.search(rx, text(F[f]) or "", re.M)
        if p:
            paths.add(p.group(1))
    out = []
    for p in sorted(paths):
        info = weight_info(p) if not p.startswith("..") else {"exists": False, "bytes": None, "sha256": None}
        r = reg_files.get(p)
        out.append({"path": p, **info, "registered": bool(r), "registry_name": r[0] if r else None, "registry_role": r[1] if r else None,
                    "sha_matches_registry": (info["sha256"] == r[2]) if (r and info["sha256"]) else None})
    return out


def scan_tables():
    tables = []
    sql_files = sorted((ROOT / D / "supabase" / "migrations").glob("*.sql"))
    writers_rx = []
    for p in sql_files:
        rel = p.relative_to(ROOT).as_posix()
        for i, ln in enumerate(text(rel).splitlines(), 1):
            m = re.search(r"create table public\.(\w+)", ln)
            if m:
                tables.append({"name": m.group(1), "at": f"{rel}:{i}", "writers": []})
            m = re.search(r"(?:insert into|update) public\.(\w+)", ln)
            if m:
                writers_rx.append((m.group(1), f"{rel}:{i}"))
    by = {t["name"]: t for t in tables}
    for name, where in writers_rx:
        if name in by:
            by[name]["writers"].append(where)
    for d in CODE_DIRS["D"]:
        for rel in code_files(d):
            t = text(rel)
            for m in re.finditer(r'\.from\("(\w+)"\)\s*\.(insert|upsert|update|delete)\(', t):
                if m.group(1) in by:
                    by[m.group(1)]["writers"].append(f"{rel}:{t.count(chr(10), 0, m.start()) + 1}")
    for t in tables:
        t["writers"] = sorted(set(t["writers"]))
    return tables


# ------------------------------------------------------------------------------- gaps
def gaps(wf) -> list:
    rows = []
    by_id = {n["id"]: n for n in wf["nodes"]}
    for n in wf["nodes"]:
        if n["lane"] == "unreached" and n["kind"] != "switch":
            rows.append(["node_unreached", n["id"], f"{n['kind']} {n['label']} not reached from the D entries",
                         at(n["path"], n["line"]), f"group {n['group']}"])
    for e in wf["edges"]:
        if not e["verified"]:
            why = "doc only" if not e.get("missing_evidence") else "anchor not found: " + "; ".join(e["missing_evidence"])
            rows.append(["edge_unverified", f"{e['from']}->{e['to']}", ", ".join(e["data"]), " ".join(e["evidence"]), why])
    for n in wf["nodes"]:
        if n["kind"] == "model" and n.get("found_in_code") is False:
            rows.append(["model_docs_only", n["id"], n["label"], at(n["path"], n["line"]), "no loader in C or D code"])
        if n["kind"] == "model" and n.get("found_in_code") is not False and not n["model"]["registered"] and "copy" not in n["source_name"]:
            rows.append(["model_unregistered_loaded", n["id"], n["label"], at(n["path"], n["line"]),
                         f"weights {n['model']['weights_path'] or 'HF/remote'}; not in models/registry.json"])
    for w in wf["inventory"]["weights"]:
        if not w["registered"] and w["path"].startswith(C):
            rows.append(["weights_unregistered_file", "weights:" + w["path"][len(C) + 1:], "weights file in homefarm.C/models not listed in registry.json", w["path"],
                         f"{w['bytes']} bytes"])
    d_code = "\n".join(text(r) for d in CODE_DIRS["D"] for r in code_files(d))
    for k in sorted(c_fields()):
        if not re.search(r"\b" + re.escape(k) + r"\b", d_code):
            rows.append(["field_c_not_in_d", f"c.field.{k}", f"C plant field {k!r} never read in D code",
                         at(F["ext"], find(F["ext"], re.escape(k))), "written by homefarm_ext.py"])
    c_code = "\n".join(text(r) for d in CODE_DIRS["C"] for r in code_files(d))
    for k in contract_fields("ScanItem") + contract_fields("Scan", skip={"items"}):
        if not re.search(r"\b" + re.escape(k) + r"\b", c_code):
            rows.append(["field_d_not_in_c", f"d.field.{k}", f"D contract field {k!r} not produced anywhere in C code",
                         at(F["contract"], find(F["contract"], r"^\s+" + re.escape(k) + r"\??:")), "contract.ts"])
    for t in wf["inventory"]["tables"]:
        if not t["writers"]:
            rows.append(["store_no_writer", f"d.table.{t['name']}", f"table {t['name']} has no insert/update in D code or SQL", t["at"], ""])
    dl = find(f"{D}/docs/decisions.md", r"`crop_prob` = 탐지 신뢰도")
    cl = find(F["engine"], r'"crop_prob": None')
    if dl and cl and by_id["d.code.build_scan"]["line"]:
        rows.append(["doc_vs_code", "d.field.crop_prob", "decision D68 says crop_prob = detector confidence; code sets null",
                     f"{D}/docs/decisions.md:{dl} {at(F['engine'], cl)}", "contract.ts comment agrees with code"])
    return rows


KEY_LIKE = re.compile(r"(?:rf_[A-Za-z0-9]{12,}|sk-[A-Za-z0-9]{12,}|sb_secret_\w+|eyJ[A-Za-z0-9_\-]{20,}|(?=[A-Za-z0-9]*[g-zG-Z])[A-Za-z0-9]{32,})")


def main():
    wf = build()
    js = json.dumps(wf, ensure_ascii=False, indent=1, sort_keys=False)
    if KEY_LIKE.search(js):
        raise SystemExit("refusing to write: key-like string in the map: " + KEY_LIKE.search(js).group(0)[:6] + "…")
    (HERE / "workflow.json").write_text(js + "\n", encoding="utf-8")
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["kind", "id", "what", "evidence", "note"])
    w.writerows(gaps(wf))
    (HERE / "gaps.csv").write_text(buf.getvalue(), encoding="utf-8")
    view = HERE / "view.html"
    if view.is_file():
        html = view.read_text(encoding="utf-8")
        a, b = "/*DATA-START*/", "/*DATA-END*/"
        i, j = html.index(a) + len(a), html.index(b)
        view.write_text(html[:i] + json.dumps(wf, ensure_ascii=False).replace("</", "<\\/") + html[j:], encoding="utf-8")
    lanes, kinds = {}, {}
    for n in wf["nodes"]:
        lanes[n["lane"]] = lanes.get(n["lane"], 0) + 1
        kinds[n["kind"]] = kinds.get(n["kind"], 0) + 1
    ver = sum(e["verified"] for e in wf["edges"])
    print(f"nodes {len(wf['nodes'])} {kinds} lanes {lanes}; edges {len(wf['edges'])} verified {ver} unverified {len(wf['edges']) - ver}")


if __name__ == "__main__":
    main()
