"""The /measure contract (homefarm.C docs/app_api.md §7) as plain functions (shared, R1 WP1, 2026-12-08).

Used by the old app's POST /api/v1/measure (alocasia-farm/measure.py) and the D analysis server's POST /v1/measure.
No web framework here: errors are MeasureError(status, message); each route turns them into its own HTTP error.
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Iterable, Optional

from PIL import Image, ImageOps

SCHEMA = "homefarm-c-plant-measure-1"
BUCKET = "photos"
MAX_PHOTO_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 50_000_000
MEASURED_KEYS = ("leaf_count", "size_class", "canopy_cm", "leaf_max_cm",
                 "colour_box_rgb", "colour_box_leaves", "colour_box_of", "colour_box_via")
STAGE_STATUSES = ("ok", "no_key", "network_error", "off")

MSG_FOREIGN_PHOTO = "내 사진만 분석할 수 있어요"
MSG_NO_PHOTO = "분석할 사진이 없어요"
MSG_TOO_BIG = "사진이 너무 커요 (20MB 까지)"
MSG_BAD_PHOTO = "사진을 읽지 못했어요"
MSG_PHOTO_UNREACHABLE = "사진을 가져오지 못했어요. 잠시 뒤 다시 해 주세요"
MSG_NOT_READY = "분석 모델이 준비되지 않았어요"


class MeasureError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def check_own_photo(photo_path: str, user_id: str) -> None:
    """Only the caller's own photos: the path starts with their user id and does not climb out."""
    if not photo_path.startswith(f"{user_id}/") or ".." in photo_path:
        raise MeasureError(403, MSG_FOREIGN_PHOTO)


def photo_size(raw: bytes) -> dict:
    """Upright size, after the size limits. 413 too big, 422 unreadable."""
    if len(raw) > MAX_PHOTO_BYTES:
        raise MeasureError(413, MSG_TOO_BIG)
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.width * im.height > MAX_PIXELS:
                raise MeasureError(413, MSG_TOO_BIG)
            w, h = ImageOps.exif_transpose(im).size
    except MeasureError:
        raise
    except Exception:
        raise MeasureError(422, MSG_BAD_PHOTO)
    return {"w": w, "h": h}


def model_label(m) -> str:
    files = (getattr(m, "entry", None) or {}).get("files", [])
    sha = next((f.get("sha256", "") for f in files if str(f.get("role", "")).startswith("final")), "")
    return f"{m.name} {m.version}" + (f" ({sha[:8]})" if sha else "")


def response(plant_id: str, photo_path: str, size: dict, metrics: dict, models: Iterable,
             cam_height_cm: float, stage_status: Optional[str]) -> dict:
    """The answer body. stage_status says why leaf stages are missing (ok | no_key | network_error | off)."""
    models = list(models)
    by_role = {("canopy" if "canopy" in m.name else "leaf"): m for m in models}
    cam = float(cam_height_cm or 0)
    return {
        "schema": SCHEMA, "plant_id": plant_id, "photo": photo_path, "photo_size": size,
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "engine": {"name": "phone_analysis",
                   "model_name": "+".join(m.name for m in models),
                   "model_version": "+".join(m.version for m in models),
                   "canopy": model_label(by_role["canopy"]) if "canopy" in by_role else None,
                   "leaf": model_label(by_role["leaf"]) if "leaf" in by_role else None},
        "measured": {k: metrics.get(k) for k in MEASURED_KEYS},
        "stage_status": stage_status if stage_status in STAGE_STATUSES else "off",
        "limits": ["알로카시아 사진으로만 학습한 모델이에요",
                   "v14 모델 점수는 cv_only 예요 (models/registry.json)",
                   "값은 제안이에요. 확인 전에는 확정값이 아니에요",
                   (f"거리 보정 적용 (CAM_HEIGHT_CM={cam:g})" if cam > 0
                    else "거리 보정 없음 (CAM_HEIGHT_CM 미설정) — cm 값은 보정 전 추정이에요")],
    }
