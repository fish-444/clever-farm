"""POST /api/v1/measure — one plant photo in Supabase Storage -> one set of measured values (docs/app_api.md §7).

Called by the CLEVER-GREEN web app (homefarm.D decisions D78, D79). Returns values only: nothing here writes PLANTS,
farm.db or growth logs. Tokens, photo paths and photos are never logged.

R1 WP1 (2026-12-08): the analyse path, the contract and the login check are the shared homefarm.C package
phone_analysis.measure (photo, service, supabase_auth); the D analysis server's POST /v1/measure runs the same code.
This old route stays and keeps working; only the FastAPI wiring and the Storage read are here.
"""

from __future__ import annotations

from typing import Callable, Optional

import requests
from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel

import _c_path  # noqa: F401
import cg_auth
from phone_analysis.measure import service as _svc
from phone_analysis.measure.service import (BUCKET, MAX_PHOTO_BYTES, MAX_PIXELS, MEASURED_KEYS,  # noqa: F401
                                            MSG_BAD_PHOTO, MSG_FOREIGN_PHOTO, MSG_NO_PHOTO, MSG_NOT_READY,
                                            MSG_PHOTO_UNREACHABLE, MSG_TOO_BIG, SCHEMA)
from providers import phone_analysis as _pa

MSG_NOT_CONFIGURED = "SUPABASE_URL / SUPABASE_PUBLISHABLE_KEY 가 없어 측정 주소를 쓸 수 없어요"


class MeasureRequest(BaseModel):
    photo_path: str
    plant_id: str
    crop: Optional[str] = None


def storage_fetch(settings: cg_auth.AuthSettings, path: str, token: str) -> bytes:
    """Read a photo from Storage as the caller (their token, RLS applies). Same rules as D scan_engine.storage_fetcher."""
    try:
        r = requests.get(f"{settings.supabase_url}/storage/v1/object/authenticated/{BUCKET}/{path}",
                         headers={"apikey": settings.publishable_key, "Authorization": f"Bearer {token}"},
                         timeout=30, stream=True)
    except requests.RequestException:
        raise HTTPException(503, MSG_PHOTO_UNREACHABLE)
    if r.status_code in (400, 401, 403, 404):
        raise HTTPException(404, MSG_NO_PHOTO)
    if r.status_code != 200:
        raise HTTPException(503, MSG_PHOTO_UNREACHABLE)
    data = r.raw.read(MAX_PHOTO_BYTES + 1, decode_content=True)
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(413, MSG_TOO_BIG)
    return data


FETCH: Callable[[cg_auth.AuthSettings, str, str], bytes] = storage_fetch   # tests swap this
HTTP_GET = requests.get                                                      # tests swap this (login check)


def photo_size(raw: bytes) -> dict:
    """Upright size, after the size limits. 413 too big, 422 unreadable."""
    try:
        return _svc.photo_size(raw)
    except _svc.MeasureError as e:
        raise HTTPException(e.status, e.message)


def _v14_models():
    """The registered v14 box detectors, or None when the app runs another engine (legacy, demo)."""
    info = _pa.ENGINE_INFO
    if info.get("engine") != "phone_analysis":
        return None
    local = getattr(info.get("stage"), "local", None)
    return getattr(local, "models", None) or None


_model_label = _svc.model_label


def status_info() -> dict:
    """For GET /api/engine: can the measure address answer, and if not, why."""
    settings = cg_auth.AuthSettings.from_env()
    if not settings.configured:
        return {"ready": False, "reason": MSG_NOT_CONFIGURED}
    if _v14_models() is None:
        return {"ready": False, "reason": MSG_NOT_READY}
    return {"ready": True, "reason": ""}


def register(app, main_module) -> None:
    settings = cg_auth.AuthSettings.from_env()        # read once at app start, like the rest of the app's env
    cg_auth.add_cors(app, settings)
    check = cg_auth.make_require_user(settings, http_get=lambda *a, **k: HTTP_GET(*a, **k))

    def require_user(authorization: Optional[str] = Header(default=None)) -> str:
        if cg_auth.bearer_token(authorization) is not None and not settings.configured:
            raise HTTPException(503, MSG_NOT_CONFIGURED)
        return check(authorization)

    @app.post("/api/v1/measure")
    def measure(body: MeasureRequest, user_id: str = Depends(require_user),
                authorization: Optional[str] = Header(default=None)):
        try:
            _svc.check_own_photo(body.photo_path, user_id)
        except _svc.MeasureError as e:
            raise HTTPException(e.status, e.message)
        models = _v14_models()
        if models is None:
            raise HTTPException(503, MSG_NOT_READY)
        raw = FETCH(settings, body.photo_path, cg_auth.bearer_token(authorization))
        size = photo_size(raw)
        metrics = main_module._analyze_file(raw)       # per-plant path only: no raw_extract, no organ step
        stage = getattr(_pa.ENGINE_INFO.get("stage"), "status", None)
        return _svc.response(body.plant_id, body.photo_path, size, metrics, models,
                             getattr(main_module, "CAM_HEIGHT_CM", 0), stage)
