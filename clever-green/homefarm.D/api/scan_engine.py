"""Real shelf-scan engine (decision D68): canopy v14 finds the plants, leaf v14 counts their leaves.

Same request / response shape as ``api/scan_stub.py`` (contract: docs/shelf_scan_contract_draft.md), plus two
D-side additions: ``grid: {rows, slots}`` in the request and ``leaf_count`` per item in the answer.

What it does
------------
- The photo is read from Supabase Storage with the caller's own token (RLS applies; no service key here).
  EXIF orientation is applied; ``photo_size`` is the upright size.
- One item per canopy box. There is no pot model: ``pot_box`` is null and ``association`` is
  ``canopy_without_pot`` for every item.
- Row / slot from the box centre: the shelf is taken as the extent of all boxes, cut into rows x slots;
  row 1 = front = bottom of the photo, slot 1 = left. (No slot code exists in homefarm.C; this is the smallest rule.)
- Crop: always ``other`` with ``crop_prob`` null: there is no crop classifier yet, so the web asks the owner
  ("종류 확인 필요") for a new plant and keeps the crop of a plant that is already registered.
- Match by place: one active plant at that place -> same_plant; none -> new_plant; more than one candidate,
  or two items in a place that has a plant -> ambiguous. Active plants with a place and no item -> missing_now.
- Grid trust (D69): the extent rule shifts every plant when a whole edge row / column is empty. When the boxes fill
  fewer distinct rows or columns than the grid, or there are fewer items than placed plants, the places are not
  trusted: every item asks (ambiguous with the plants at and around its place), missing_now is empty, and the
  answer says ``grid_trusted: false``. (A third check, "boxes cover too little of the photo", needs a tuned number: skipped.)
- The server only answers; it never writes to the database (D64).

Weights come from ``CG_MODELS_DIR`` (manifest.json next to them); nothing is loaded from homefarm.C.
"""

from __future__ import annotations

import hashlib
import io
import json
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import requests
from fastapi import Depends, FastAPI, Header, HTTPException
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from api.measure_route import MeasureRequest
from api.scan_stub import MSG_FOREIGN_PHOTO, PlantIn
from api.supabase_auth import AuthSettings, add_cors, bearer_token, make_require_user

# ---- thresholds (proposed values: not tuned, the owner decides after a scored run) ----
LOW_CONFIDENCE = 0.5      # proposed value: canopy confidence under this -> needs_check
WIDE_FACTOR = 1.6         # proposed value: box wider than this many slot widths -> likely two plants merged
EDGE_FRACTION = 0.005     # proposed value: a box this close to the photo border (share of the side) is cut by it

MAX_PHOTO_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 50_000_000
BUCKET = "photos"

MSG_NO_PHOTO = "분석할 사진이 없어요"
MSG_TOO_BIG = "사진이 너무 커요 (20MB 까지)"
MSG_BAD_PHOTO = "사진을 읽지 못했어요"
MSG_PHOTO_UNREACHABLE = "사진을 가져오지 못했어요. 잠시 뒤 다시 해 주세요"
MSG_NOT_READY = "분석 모델이 준비되지 않았어요"
MSG_NO_GRID = "온실의 줄·칸 수가 필요해요"

LIMITS = "알로카시아만 학습 · 화분 모델 없음 · 붙은 포기는 하나로 잡힐 수 있음 · 작은 잎·새순은 덜 셈 · 잠정"

REASON_SHARED = "한 칸에 둘"
REASON_WIDE = "두 포기가 하나로 잡혔을 수 있음"
REASON_EDGE = "사진 가장자리에서 잘림"
REASON_GRID = "선반 범위를 확신할 수 없음 — 자리를 확인해 주세요"


class Grid(BaseModel):
    rows: int = Field(ge=1, le=50)
    slots: int = Field(ge=1, le=50)


class EngineRequest(BaseModel):
    shelf_id: str = Field(min_length=1, max_length=64)
    photo_path: Optional[str] = Field(default=None, max_length=512)
    plants: List[PlantIn] = Field(default_factory=list, max_length=500)
    scan_index: int = Field(default=0, ge=0)  # stub only; ignored here
    grid: Optional[Grid] = None


Box = Tuple[float, float, float, float]


@dataclass
class Det:
    box: Box
    conf: float


# ---------------------------------------------------------------- pure rules (tested without models)

def place_of(boxes: Sequence[Box], rows: int, slots: int) -> List[Tuple[int, int, float]]:
    """(row, slot, margin) per box. margin is 0 at a cell border and 1 at its centre (feeds confidence_parts.slot)."""
    if not boxes:
        return []
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    cw, ch = max(x1 - x0, 1e-6) / slots, max(y1 - y0, 1e-6) / rows
    out = []
    for b in boxes:
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        col = min(int((cx - x0) / cw), slots - 1)
        lane = min(int((y1 - cy) / ch), rows - 1)  # counted from the bottom: row 1 = front
        fx = (cx - x0) / cw - col
        fy = (y1 - cy) / ch - lane
        margin = min(1.0, 2 * min(fx, 1 - fx, fy, 1 - fy))
        out.append((lane + 1, col + 1, round(max(margin, 0.0), 3)))
    return out


def leaf_counts(canopies: Sequence[Box], leaves: Sequence[Box]) -> List[int]:
    """Leaves per canopy: a leaf counts for the smallest canopy that holds its centre (innermost, as in the app)."""
    counts = [0] * len(canopies)
    for lf in leaves:
        cx, cy = (lf[0] + lf[2]) / 2, (lf[1] + lf[3]) / 2
        inside = [i for i, c in enumerate(canopies) if c[0] <= cx <= c[2] and c[1] <= cy <= c[3]]
        if inside:
            counts[min(inside, key=lambda i: (canopies[i][2] - canopies[i][0]) * (canopies[i][3] - canopies[i][1]))] += 1
    return counts


def grid_trusted(places: Sequence[Tuple[int, int, float]], grid: Grid, placed_plants: int) -> bool:
    """False when an empty edge row / column may have stretched the grid, or something is missing."""
    rows = {r for r, _, _ in places}
    cols = {s for _, s, _ in places}
    return len(rows) >= grid.rows and len(cols) >= grid.slots and len(places) >= placed_plants


def near_first(at_place: Dict[Tuple[int, int], List[str]], row: int, slot: int) -> List[str]:
    """Plants at (row, slot) and its 8 neighbours, nearest place first."""
    near = sorted((abs(r - row) + abs(s - slot), (r, s)) for (r, s) in at_place
                  if abs(r - row) <= 1 and abs(s - slot) <= 1)
    return [pid for _, place in near for pid in at_place[place]]


def build_scan(canopies: Sequence[Det], leaves: Sequence[Box], size: Tuple[int, int], grid: Grid,
               plants: Sequence[PlantIn]) -> Tuple[List[dict], List[str], bool]:
    """Items, missing_now and grid_trusted for one photo. Pure: the same boxes always give the same answer."""
    w, h = size
    boxes = [d.box for d in canopies]
    places = place_of(boxes, grid.rows, grid.slots)
    counts = leaf_counts(boxes, leaves)
    edge_x, edge_y = max(2.0, EDGE_FRACTION * w), max(2.0, EDGE_FRACTION * h)
    slot_width = (max(b[2] for b in boxes) - min(b[0] for b in boxes)) / grid.slots if boxes else 0.0

    at_place: Dict[Tuple[int, int], List[str]] = {}
    for p in plants:
        if p.row is not None and p.slot is not None:
            at_place.setdefault((p.row, p.slot), []).append(p.plant_id)
    per_place: Dict[Tuple[int, int], int] = {}
    for row, slot, _ in places:
        per_place[(row, slot)] = per_place.get((row, slot), 0) + 1
    trusted = grid_trusted(places, grid, sum(len(ids) for ids in at_place.values()))

    items = []
    for i, (det, (row, slot, margin), leaf_n) in enumerate(zip(canopies, places, counts), start=1):
        b = det.box
        reasons = []
        if per_place[(row, slot)] > 1:
            reasons.append(REASON_SHARED)
        if slot_width and (b[2] - b[0]) > WIDE_FACTOR * slot_width:
            reasons.append(REASON_WIDE)
        if b[0] <= edge_x or b[1] <= edge_y or b[2] >= w - edge_x or b[3] >= h - edge_y:
            reasons.append(REASON_EDGE)

        if not trusted:
            reasons.append(REASON_GRID)
            margin = 0.0
        candidates = at_place.get((row, slot), []) if trusted else near_first(at_place, row, slot)
        if len(candidates) > 1 or (candidates and (per_place[(row, slot)] > 1 or not trusted)):
            match, plant_id = "ambiguous", None
        elif candidates:
            match, plant_id = "same_plant", candidates[0]
        else:
            match, plant_id = "new_plant", None

        conf = round(det.conf, 3)
        needs = conf < LOW_CONFIDENCE or bool(reasons) or match == "ambiguous" or not trusted
        items.append({
            "item_id": str(i),
            "canopy_box": [round(v) for v in b],
            "pot_box": None,
            "association": "canopy_without_pot",
            "row": row,
            "slot": slot,
            "slot_reason": " · ".join(reasons) or None,
            "crop_type": "other",
            "crop_prob": None,
            "match": match,
            "plant_id": plant_id,
            "candidate_plant_ids": list(candidates) if match == "ambiguous" else [],
            "confidence": round(min(conf, margin), 3),
            # association has no model behind it: 0. slot / match come from the place rule's margin.
            "confidence_parts": {"detector": conf, "association": 0.0, "slot": margin, "crop": None,
                                 "match": 0.0 if match == "ambiguous" else margin},
            "registration_status": "needs_check" if needs else "auto",
            "registered_by": "auto",
            "leaf_count": leaf_n,
        })
    seen = {(it["row"], it["slot"]) for it in items}
    missing = [pid for place, ids in at_place.items() if place not in seen for pid in ids] if trusted else []
    return items, missing, trusted


def summary_of(items: Sequence[dict]) -> dict:
    by_status: Dict[str, int] = {}
    by_match: Dict[str, int] = {}
    for it in items:
        by_status[it["registration_status"]] = by_status.get(it["registration_status"], 0) + 1
        by_match[it["match"]] = by_match.get(it["match"], 0) + 1
    return {"by_status": by_status, "by_match": by_match}


def open_photo(data: bytes) -> Image.Image:
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail=MSG_TOO_BIG)
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > MAX_PIXELS:
                raise HTTPException(status_code=413, detail=MSG_TOO_BIG)
            return ImageOps.exif_transpose(im).convert("RGB")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=422, detail=MSG_BAD_PHOTO)


# ---------------------------------------------------------------- models

class ModelsMissing(Exception):
    pass


def read_manifest(models_dir: Path) -> List[dict]:
    """The manifest entries, each with its file checked against its sha256. Raises ModelsMissing with a plain reason."""
    path = Path(models_dir) / "manifest.json"
    if not path.is_file():
        raise ModelsMissing(f"no manifest.json in CG_MODELS_DIR ({models_dir})")
    entries = json.loads(path.read_text(encoding="utf-8"))["models"]
    for role in ("canopy", "leaf"):
        e = next((m for m in entries if m.get("role") == role), None)
        if e is None:
            raise ModelsMissing(f"manifest has no {role} model")
        f = Path(models_dir) / e["file"]
        if not f.is_file():
            raise ModelsMissing(f"weights missing: {e['file']}")
        if hashlib.sha256(f.read_bytes()).hexdigest() != e["sha256"]:
            raise ModelsMissing(f"weights do not match the manifest sha256: {e['file']}")
    return entries


class YoloEngine:
    """Both detectors, loaded once. detect() is serialized by a lock so two scans cannot exhaust memory."""

    def __init__(self, models_dir: Path):
        self.entries = read_manifest(models_dir)
        import torch
        from ultralytics import YOLO

        self.device = 0 if torch.cuda.is_available() else "cpu"
        self.models = {e["role"]: (YOLO(str(Path(models_dir) / e["file"])), e) for e in self.entries
                       if e["role"] in ("canopy", "leaf")}
        self.lock = threading.Lock()

    def describe(self) -> Dict[str, str]:
        out = {e["role"]: f"{e['name']} {e['version']} ({e['sha256'][:8]})" for _, e in self.models.values()}
        out["device"] = "gpu" if self.device == 0 else "cpu"
        out["limits"] = LIMITS
        return out

    def _run(self, role: str, image: Image.Image) -> List[Det]:
        model, e = self.models[role]
        r = model.predict(image, conf=e["confidence"], imgsz=e["imgsz"], device=self.device, verbose=False)[0]
        return [Det(tuple(float(v) for v in b.xyxy[0]), float(b.conf[0])) for b in (r.boxes if r.boxes is not None else [])]

    def detect(self, image: Image.Image) -> Tuple[List[Det], List[Box]]:
        with self.lock:
            canopies = self._run("canopy", image)
            leaves = [d.box for d in self._run("leaf", image)]
        return canopies, leaves


# ---------------------------------------------------------------- server

def storage_fetcher(settings: AuthSettings) -> Callable[[str, str], bytes]:
    """Read a photo from Storage as the caller (their token, RLS applies)."""

    def fetch(path: str, token: str) -> bytes:
        try:
            r = requests.get(f"{settings.supabase_url}/storage/v1/object/authenticated/{BUCKET}/{path}",
                             headers={"apikey": settings.publishable_key, "Authorization": f"Bearer {token}"},
                             timeout=30, stream=True)
        except requests.RequestException:
            raise HTTPException(status_code=503, detail=MSG_PHOTO_UNREACHABLE)
        if r.status_code in (400, 401, 403, 404):
            raise HTTPException(status_code=404, detail=MSG_NO_PHOTO)
        if r.status_code != 200:
            raise HTTPException(status_code=503, detail=MSG_PHOTO_UNREACHABLE)
        data = r.raw.read(MAX_PHOTO_BYTES + 1, decode_content=True)
        if len(data) > MAX_PHOTO_BYTES:
            raise HTTPException(status_code=413, detail=MSG_TOO_BIG)
        return data

    return fetch


def build_app(settings: AuthSettings, engine=None, engine_error: Optional[str] = None, require_user=None,
              fetch_photo: Optional[Callable[[str, str], bytes]] = None, measurer=None,
              measurer_error: Optional[str] = None) -> FastAPI:
    """``engine`` has ``detect(image)`` and ``describe()``; None with ``engine_error`` = models missing (503, said in /health).

    ``measurer`` (api/measure_route.Measurer) answers POST /v1/measure; None = 503 (R1 WP1).
    """
    app = FastAPI(title="CLEVER-GREEN scan server")
    add_cors(app, settings)
    require_user = require_user or make_require_user(settings)
    fetch_photo = fetch_photo or storage_fetcher(settings)

    @app.get("/health")
    def health():
        measure = ({"ok": True, "models": measurer.describe()} if measurer is not None
                   else {"ok": False, "error": measurer_error or "measure models not loaded"})
        if engine is None:
            return {"ok": False, "engine": "real", "error": engine_error or "models not loaded", "measure": measure}
        return {"ok": True, "engine": "real", "models": engine.describe(), "measure": measure}

    @app.post("/v1/measure")
    def measure(body: MeasureRequest, user_id: str = Depends(require_user),
                authorization: Optional[str] = Header(default=None)):
        """One plant photo -> the per-plant values (contract: homefarm.C docs/app_api.md §7). Writes nothing."""
        if not body.photo_path.startswith(f"{user_id}/") or ".." in body.photo_path:
            raise HTTPException(status_code=403, detail=MSG_FOREIGN_PHOTO)
        if measurer is None:
            raise HTTPException(status_code=503, detail=MSG_NOT_READY)
        svc = measurer.service
        raw = fetch_photo(body.photo_path, bearer_token(authorization) or "")
        try:
            size = svc.photo_size(raw)
            metrics, stage_status = measurer.measure(raw)
        except svc.MeasureError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.message)
        except measurer.photo.PhotoError:
            raise HTTPException(status_code=422, detail=MSG_BAD_PHOTO)
        return svc.response(body.plant_id, body.photo_path, size, metrics, measurer.models,
                            measurer.cam_height_cm, stage_status)

    @app.post("/v1/scan")
    def scan(body: EngineRequest, user_id: str = Depends(require_user), authorization: Optional[str] = Header(default=None)):
        if body.photo_path is None:
            raise HTTPException(status_code=400, detail=MSG_NO_PHOTO)
        if not body.photo_path.startswith(f"{user_id}/") or ".." in body.photo_path:
            raise HTTPException(status_code=403, detail=MSG_FOREIGN_PHOTO)
        if body.grid is None:
            raise HTTPException(status_code=400, detail=MSG_NO_GRID)
        if engine is None:
            raise HTTPException(status_code=503, detail=MSG_NOT_READY)
        image = open_photo(fetch_photo(body.photo_path, bearer_token(authorization) or ""))
        canopies, leaves = engine.detect(image)
        items, missing, trusted = build_scan(canopies, leaves, image.size, body.grid, body.plants)
        return {
            "scan_id": f"scan-{uuid.uuid4()}",
            "photo": body.photo_path,
            "photo_size": {"w": image.width, "h": image.height},
            "taken_at": datetime.now(timezone.utc).isoformat(),
            "shelf_id": body.shelf_id,
            "engine": engine.describe(),
            "items": items,
            "missing_now": missing,
            "grid_trusted": trusted,
            "summary": summary_of(items),
        }

    return app


def load_engine(models_dir: Optional[str]) -> Tuple[Optional[YoloEngine], Optional[str], float]:
    """(engine, error, seconds). Never falls back to fake answers: a failure is returned as text."""
    started = time.perf_counter()
    if not models_dir:
        return None, "CG_MODELS_DIR is not set", 0.0
    try:
        return YoloEngine(Path(models_dir)), None, time.perf_counter() - started
    except ModelsMissing as exc:
        return None, str(exc), time.perf_counter() - started
