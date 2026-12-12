"""Real shelf-scan engine (decision D68): the plant finder (SCAN_FINDER, default plant_finder D116; or canopy v14) finds
the plants; leaf v14 counts their leaves only when SCAN_LEAF_COUNT is on (off in the registration release, D120).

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
- ``expected_pots`` (optional, owner's typed "pots in this photo", 1-99) is echoed with ``found_count`` and
  ``count_status`` (match / fewer / more / not_given). It never changes the boxes (U1, decision D99).
- The server only answers; it never writes to the database (D64).

Weights come from ``CG_MODELS_DIR`` (manifest.json next to them); nothing is loaded from homefarm.C.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Literal, Optional, Sequence, Tuple
from urllib.parse import quote

import requests
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from PIL import Image, ImageOps
from pydantic import BaseModel, Field, StrictInt

from api.measure_route import MeasureRequest
from api.shape_route import ShapeRequest, Shapes
from api.scan_stub import MSG_FOREIGN_PHOTO, PlantIn, count_fields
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

FINDERS = ("v14", "plant_finder")   # SCAN_FINDER; the server default is plant_finder (D116), v14 by the switch
# D113 + D115: the owner's photo-time pick -> finder. Both go to the plant finder for now: on a mixed foliage shelf
# (14 pots) v14 found 3 and the plant finder 12. The web does not send plant_kind any more (D116); v14 runs only with SCAN_FINDER=v14.
FINDER_OF_KIND = {"foliage": "plant_finder", "other": "plant_finder"}
RELEASES = ("full", "registration")  # CG_RELEASE; registration = no /v1/measure, no SAM / Roboflow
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
    expected_pots: Optional[StrictInt] = Field(default=None, ge=1, le=99)  # owner's "pots in this photo"; flag only
    # D113: the owner's pick at photo time, mapped by FINDER_OF_KIND; None = the SCAN_FINDER default.
    plant_kind: Optional[Literal["foliage", "other"]] = None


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


def build_scan(canopies: Sequence[Det], leaves: Optional[Sequence[Box]], size: Tuple[int, int], grid: Optional[Grid],
               plants: Sequence[PlantIn]) -> Tuple[List[dict], List[str], bool]:
    """Items, missing_now and grid_trusted for one photo. Pure: the same boxes always give the same answer.
    grid None (places flow, D105): no slots and no matching; box i gets row 1, slot i, every item is a new plant."""
    w, h = size
    boxes = [d.box for d in canopies]
    if grid is None:
        plants = []
    places = place_of(boxes, grid.rows, grid.slots) if grid else [(1, i, 1.0) for i in range(1, len(boxes) + 1)]
    counts = leaf_counts(boxes, leaves) if leaves is not None else [None] * len(boxes)  # SCAN_LEAF_COUNT off
    edge_x, edge_y = max(2.0, EDGE_FRACTION * w), max(2.0, EDGE_FRACTION * h)
    slot_width = (max(b[2] for b in boxes) - min(b[0] for b in boxes)) / grid.slots if boxes and grid else 0.0

    at_place: Dict[Tuple[int, int], List[str]] = {}
    for p in plants:
        if p.row is not None and p.slot is not None:
            at_place.setdefault((p.row, p.slot), []).append(p.plant_id)
    per_place: Dict[Tuple[int, int], int] = {}
    for row, slot, _ in places:
        per_place[(row, slot)] = per_place.get((row, slot), 0) + 1
    trusted = grid_trusted(places, grid, sum(len(ids) for ids in at_place.values())) if grid else True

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


def read_manifest(models_dir: Path, roles: Sequence[str] = ("canopy", "leaf")) -> List[dict]:
    """The manifest entries; the file of each role in ``roles`` is checked against its sha256 (D68).

    Raises ModelsMissing with a plain reason. Only the roles in use are needed, so an image can ship without the others."""
    path = Path(models_dir) / "manifest.json"
    if not path.is_file():
        raise ModelsMissing(f"no manifest.json in CG_MODELS_DIR ({models_dir})")
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))["models"]
        if not isinstance(entries, list) or not all(isinstance(m, dict) for m in entries):
            raise TypeError("models must be a list of objects")
    except (OSError, ValueError, KeyError, TypeError) as exc:  # said in /health, not a crash at start
        raise ModelsMissing(f"manifest.json cannot be read: {exc}") from exc
    for role in roles:
        found = [m for m in entries if m.get("role") == role]
        if not found:
            raise ModelsMissing(f"manifest has no {role} model")
        if len(found) > 1:  # the checked file and the loaded file must be the same one
            raise ModelsMissing(f"manifest has more than one {role} model")
        e = found[0]
        f = Path(models_dir) / e["file"]
        if not f.is_file():
            raise ModelsMissing(f"weights missing: {e['file']}")
        if hashlib.sha256(f.read_bytes()).hexdigest() != e["sha256"]:
            raise ModelsMissing(f"weights do not match the manifest sha256: {e['file']}")
    return entries


class YoloEngine:
    """Both detectors, loaded once. detect() is serialized by a lock so two scans cannot exhaust memory."""

    def __init__(self, models_dir: Path, finder: str = "v14", leaf_count: bool = True):
        if finder not in FINDERS:
            raise ModelsMissing(f"SCAN_FINDER must be one of {FINDERS}, not {finder!r}")
        self.models_dir = models_dir
        self.entries = read_manifest(models_dir, roles=())
        self.finder, self.finder_role = finder, ("canopy" if finder == "v14" else "plant_finder")
        wanted = {self.finder_role} | ({"leaf"} if leaf_count else set())
        missing = wanted - {e["role"] for e in self.entries}
        if missing:  # no fallback to another finder: the switch says which one runs
            raise ModelsMissing(f"no manifest entry for {sorted(missing)} (SCAN_FINDER={finder})")
        read_manifest(models_dir, roles=sorted(wanted))  # files + sha256 of the models this server runs
        import torch
        from ultralytics import YOLO

        self.device = 0 if torch.cuda.is_available() else "cpu"
        self.load = lambda e: (YOLO(str(Path(models_dir) / e["file"])), e)
        self.models = {e["role"]: self.load(e) for e in self.entries if e["role"] in wanted}
        self.lock = threading.Lock()

    def describe(self) -> Dict[str, str]:
        out = {e["role"]: f"{e['name']} {e['version']} ({e['sha256'][:8]})" for _, e in self.models.values()}
        out["finder"] = self.finder
        out["device"] = "gpu" if self.device == 0 else "cpu"
        out["limits"] = LIMITS
        return out

    def _run(self, role: str, image: Image.Image) -> List[Det]:
        model, e = self.models[role]
        extra = {k: e[k] for k in ("iou", "max_det") if k in e}  # plant finder placeholders; v14 keeps its old call
        r = model.predict(image, conf=e["confidence"], imgsz=e["imgsz"], device=self.device, verbose=False, **extra)[0]
        return [Det(tuple(float(v) for v in b.xyxy[0]), float(b.conf[0])) for b in (r.boxes if r.boxes is not None else [])]

    def detect(self, image: Image.Image, finder: Optional[str] = None) -> Tuple[List[Det], Optional[List[Box]]]:
        """(finder boxes, leaf boxes or None when SCAN_LEAF_COUNT is off). Both finders give the same Det shape.
        ``finder`` = this photo's finder (D113); the other finder is loaded on its first use, never as a fallback."""
        role = self.finder_role if finder is None else ("canopy" if finder == "v14" else "plant_finder")
        with self.lock:
            if role not in self.models:
                entry = next((e for e in self.entries if e["role"] == role), None)
                if entry is None:
                    raise ModelsMissing(f"no manifest entry for {role!r}")
                read_manifest(self.models_dir, roles=[role])  # same sha256 check as the models loaded at start (D68)
                self.models[role] = self.load(entry)
            canopies = self._run(role, image)
            leaves = [d.box for d in self._run("leaf", image)] if "leaf" in self.models else None
        return canopies, leaves


# ---------------------------------------------------------------- server

SAFE_PART = re.compile(r"[A-Za-z0-9._-]+")  # one segment of a photo path in the bucket


def own_photo(photo_path: str, user_id: str):
    parts = photo_path.split("/")
    if (parts[0] != user_id or len(parts) < 2
            or not all(SAFE_PART.fullmatch(p) and p not in (".", "..") for p in parts[1:])):
        raise HTTPException(status_code=403, detail=MSG_FOREIGN_PHOTO)


def storage_fetcher(settings: AuthSettings) -> Callable[[str, str], bytes]:
    """Read a photo from Storage as the caller (their token, RLS applies)."""

    def fetch(path: str, token: str) -> bytes:
        try:
            r = requests.get(f"{settings.supabase_url}/storage/v1/object/authenticated/{BUCKET}/{quote(path, safe='/')}",
                             headers={"apikey": settings.publishable_key, "Authorization": f"Bearer {token}"},
                             timeout=30, stream=True)
        except requests.RequestException:
            raise HTTPException(status_code=503, detail=MSG_PHOTO_UNREACHABLE)
        with r:  # stream=True: give the connection back on every path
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
              measurer_error: Optional[str] = None, shapes=None, release: str = "full") -> FastAPI:
    """``engine`` has ``detect(image)`` and ``describe()``; None with ``engine_error`` = models missing (503, said in /health).

    ``measurer`` (api/measure_route.Measurer) answers POST /v1/measure; None = 503 (R1 WP1).
    ``release`` "registration" does not mount /v1/measure at all (404). ``shapes`` (api/shape_route.Shapes) answers
    POST /v1/scan/{scan_id}/shapes; None = every shape null with shape_status "model_missing".
    """
    if release not in RELEASES:
        raise ValueError(f"release must be one of {RELEASES}")
    app = FastAPI(title="CLEVER-GREEN scan server")
    add_cors(app, settings)
    require_user = require_user or make_require_user(settings)
    fetch_photo = fetch_photo or storage_fetcher(settings)

    @app.get("/health")
    def health():
        measure = ({"ok": True, "models": measurer.describe()} if measurer is not None
                   else {"ok": False, "error": measurer_error or "measure models not loaded"})
        if release == "registration":
            measure = {"ok": False, "error": "not in the registration release"}
        shape = shapes.describe() if shapes is not None else {"model": None, "loaded": False, "error": "not set up"}
        if engine is None:  # 503: a start check (Cloud Run startupProbe) keeps the old revision serving
            return JSONResponse(status_code=503, content={
                "ok": False, "engine": "real", "release": release, "error": engine_error or "models not loaded",
                "measure": measure, "shapes": shape})
        return {"ok": True, "engine": "real", "release": release, "models": engine.describe(), "measure": measure,
                "shapes": shape}

    @app.post("/v1/scan/{scan_id}/shapes")
    def scan_shapes(scan_id: str, body: ShapeRequest, user_id: str = Depends(require_user),
                    authorization: Optional[str] = Header(default=None)):
        """Shape top-3 for the boxes the owner kept after the count check. Writes nothing."""
        own_photo(body.photo_path, user_id)
        if not all(math.isfinite(v) for it in body.items for v in it.box):
            raise HTTPException(status_code=422, detail="box must be four finite numbers")
        if not body.items:
            return {"scan_id": scan_id, "shape_model": None, "shape_status": "ok", "items": []}
        holder = shapes if shapes is not None else Shapes(None)
        image = open_photo(fetch_photo(body.photo_path, bearer_token(authorization) or ""))
        return holder.answer(scan_id, image, body.items)

    if release == "full":
        mount_measure(app, require_user, fetch_photo, measurer)

    @app.post("/v1/scan")
    def scan(body: EngineRequest, user_id: str = Depends(require_user), authorization: Optional[str] = Header(default=None)):
        if body.photo_path is None:
            raise HTTPException(status_code=400, detail=MSG_NO_PHOTO)
        own_photo(body.photo_path, user_id)
        if engine is None:
            raise HTTPException(status_code=503, detail=MSG_NOT_READY)
        image = open_photo(fetch_photo(body.photo_path, bearer_token(authorization) or ""))
        finder = FINDER_OF_KIND.get(body.plant_kind)
        try:
            canopies, leaves = engine.detect(image, finder) if finder else engine.detect(image)
        except ModelsMissing:
            raise HTTPException(status_code=503, detail=MSG_NOT_READY)
        items, missing, trusted = build_scan(canopies, leaves, image.size, body.grid, body.plants)
        return {
            "scan_id": f"scan-{uuid.uuid4()}",
            "photo": body.photo_path,
            "photo_size": {"w": image.width, "h": image.height},
            "taken_at": datetime.now(timezone.utc).isoformat(),
            "shelf_id": body.shelf_id,
            "engine": {**engine.describe(), **({"finder": finder} if finder else {})},
            "items": items,
            "missing_now": missing,
            "grid_trusted": trusted,
            "summary": summary_of(items),
            **count_fields(body.expected_pots, items),
        }

    return app


def mount_measure(app: FastAPI, require_user, fetch_photo, measurer) -> None:
    """POST /v1/measure (full release only)."""

    @app.post("/v1/measure")
    def measure(body: MeasureRequest, user_id: str = Depends(require_user),
                authorization: Optional[str] = Header(default=None)):
        """One plant photo -> the per-plant values (contract: homefarm.C docs/app_api.md §7). Writes nothing."""
        own_photo(body.photo_path, user_id)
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


def load_engine(models_dir: Optional[str], finder: str = "v14", leaf_count: bool = True
                ) -> Tuple[Optional[YoloEngine], Optional[str], float]:
    """(engine, error, seconds). Never falls back to fake answers: a failure is returned as text."""
    started = time.perf_counter()
    if not models_dir:
        return None, "CG_MODELS_DIR is not set", 0.0
    try:
        return YoloEngine(Path(models_dir), finder, leaf_count), None, time.perf_counter() - started
    except ModelsMissing as exc:
        return None, str(exc), time.perf_counter() - started
