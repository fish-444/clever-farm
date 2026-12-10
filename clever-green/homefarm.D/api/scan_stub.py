"""Test stub for the shelf-scan analysis server (decision D64). NOT a model.

homefarm C's scan server does not exist yet. Until it does, this stub answers ``POST /v1/scan`` with the
fixture scans (``mockup/demo/shelf_scan_fixture.json``) so the whole path can run against Supabase:
upload -> scan row -> items -> owner actions -> undo.

Contract (draft, docs/shelf_scan_contract_draft.md)
---------------------------------------------------
Request  JSON: ``{"shelf_id": str, "photo_path": str | null,
                  "plants": [{"plant_id": str, "row": int | null, "slot": int | null, "crop": str | null}],
                  "scan_index": int, "expected_pots": int 1-99 | null}``
         Header ``Authorization: Bearer <Supabase access token>`` (checked with api/supabase_auth.py).
Response JSON: the contract's Scan object. ``engine`` says plainly that this is a stub.

What the stub does with the input
---------------------------------
- ``scan_index`` 0 -> fixture scan 1, 1 or more -> fixture scan 2 (the last one repeats). Stub-only field.
- The fixture names plants by its own ids ("p1", "pl-scan-001-2"). Each is replaced by the caller's plant that
  stands at the place where the fixture expects that plant; an id with no plant there is left as it is
  (the app then treats the item as a new plant).
- ``photo_path`` must be inside the caller's own folder (``<user id>/...``); it is echoed back as ``photo``.
  The stub never opens the photo.

Run:  python api/run_stub.py   (from homefarm.D, with the analysis venv)
"""

from __future__ import annotations

import copy
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field, StrictInt

from api.supabase_auth import AuthSettings, add_cors, make_require_user

FIXTURE_PATH = Path(__file__).resolve().parents[1] / "mockup" / "demo" / "shelf_scan_fixture.json"
STUB_ENGINE = {"stub": "시험용 가짜 응답 (모델 아님) — homefarm.D/api/scan_stub.py"}
MSG_FOREIGN_PHOTO = "내 사진만 분석할 수 있어요"


class PlantIn(BaseModel):
    plant_id: str
    row: Optional[int] = None
    slot: Optional[int] = None
    crop: Optional[str] = None


class ScanRequest(BaseModel):
    shelf_id: str = Field(min_length=1, max_length=64)
    photo_path: Optional[str] = Field(default=None, max_length=512)
    plants: List[PlantIn] = Field(default_factory=list, max_length=500)
    scan_index: int = Field(default=0, ge=0)
    expected_pots: Optional[StrictInt] = Field(default=None, ge=1, le=99)


def count_fields(expected_pots: Optional[int], items: list) -> dict:
    """The owner's typed "pots in this photo" against the items found (U1: flag only, boxes unchanged)."""
    found = len(items)
    status = ("not_given" if expected_pots is None else "match" if found == expected_pots
              else "fewer" if found < expected_pots else "more")
    return {"expected_pots": expected_pots, "found_count": found, "count_status": status}


def fixture_places(fixture: dict) -> Dict[str, Tuple[int, int]]:
    """Fixture plant id -> (row, slot) where the fixture expects that plant before its second scan."""
    places: Dict[str, Tuple[int, int]] = {}
    for plant in fixture["demo_seed"]["plants"]:
        if plant.get("row") is not None and plant.get("slot") is not None:
            places[plant["plant_id"]] = (plant["row"], plant["slot"])
    first = fixture["scans"][0]
    for item in first["items"]:
        places[f"pl-{first['scan_id']}-{item['item_id']}"] = (item["row"], item["slot"])
        if item.get("plant_id"):
            places[item["plant_id"]] = (item["row"], item["slot"])
    return places


def stub_answer(fixture: dict, request: ScanRequest, now: datetime) -> dict:
    """The fixture scan for this request, with fixture plant ids replaced by the caller's plant ids."""
    scans = fixture["scans"]
    scan = copy.deepcopy(scans[min(request.scan_index, len(scans) - 1)])
    places = fixture_places(fixture)
    at_place = {(p.row, p.slot): p.plant_id for p in request.plants if p.row is not None and p.slot is not None}

    def real(plant_id: Optional[str]) -> Optional[str]:
        if plant_id is None:
            return None
        return at_place.get(places.get(plant_id, (None, None)), plant_id)

    for item in scan["items"]:
        item["plant_id"] = real(item.get("plant_id"))
        item["candidate_plant_ids"] = [real(c) for c in item.get("candidate_plant_ids", [])]
    scan["missing_now"] = [real(m) for m in scan.get("missing_now", [])]
    scan["scan_id"] = f"stub-{uuid.uuid4()}"
    scan["shelf_id"] = request.shelf_id
    scan["taken_at"] = now.isoformat()
    scan["engine"] = dict(STUB_ENGINE)
    if request.photo_path:
        scan["photo"] = request.photo_path
    scan.update(count_fields(request.expected_pots, scan["items"]))
    return scan


def build_app(settings: AuthSettings, fixture_path: Path = FIXTURE_PATH, require_user=None) -> FastAPI:
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    app = FastAPI(title="CLEVER-GREEN scan stub (test only)")
    add_cors(app, settings)
    require_user = require_user or make_require_user(settings)

    @app.get("/health")
    def health():
        return {"ok": True, "engine": "stub"}

    @app.post("/v1/scan")
    def scan(body: ScanRequest, user_id: str = Depends(require_user)):
        if body.photo_path is not None and not body.photo_path.startswith(f"{user_id}/"):
            raise HTTPException(status_code=403, detail=MSG_FOREIGN_PHOTO)
        return stub_answer(fixture, body, datetime.now(timezone.utc))

    return app
