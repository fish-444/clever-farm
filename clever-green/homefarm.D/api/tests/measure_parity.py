"""Same photos through the old C route (/api/v1/measure in alocasia-farm) and the D route (/v1/measure).

Used by test_measure_parity.py and, once, to write fixtures/measure_golden_before.json from the C route as it was
before the R1 move (2026-12-08). Real v14 weights run; login and Storage are faked; no network, no Roboflow
(stage provider off), no SAM, no PHOTO_DIR / farm.db. Photos are read-only from homefarm.C/data/phone.

    python -I -X utf8 api/tests/measure_parity.py old api/tests/fixtures/measure_golden_before.json
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
from pathlib import Path

D_ROOT = Path(__file__).resolve().parents[2]
C_ROOT = Path(os.environ.get("HOMEFARM_C_PATH") or D_ROOT.parent / "homefarm.C")
OLD_APP = C_ROOT / "alocasiafarm" / "alocasia-farm"
USER = "11111111-2222-3333-4444-555555555555"
TOKEN = {"Authorization": "Bearer good-token"}
# Fixed list: 3 JPEGs (12-02) + 5 HEICs (07-08) turned into JPEG in memory (the web uploads JPEG).
PHOTOS = ["alocasia_2026-12-02/raw/IMG_20261202_01_leaf_silver.jpg",
          "alocasia_2026-12-02/raw/IMG_20261202_02_whole_oblique.jpg",
          "alocasia_2026-12-02/raw/IMG_20261202_03_leaf_variegated.jpg",
          "alocasia_2026-07_08/raw/IMG_7063.HEIC", "alocasia_2026-07_08/raw/IMG_7064.HEIC",
          "alocasia_2026-07_08/raw/IMG_7065.HEIC", "alocasia_2026-07_08/raw/IMG_7066.HEIC",
          "alocasia_2026-07_08/raw/IMG_7067.HEIC"]
# The run's own env: the stage provider and the heavy extras stay off so only the P1 path runs.
ENV = {"FARM_ENGINE": "phone_analysis", "FARM_DB": "", "PHOTO_DIR": "", "ROBOFLOW_API_KEY": " ",
       "ROBOFLOW_API_KEY_ALOCASIA": " ", "LEAF_STAGE_PROVIDER": "off",
       "SUPABASE_URL": "https://example.supabase.co", "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test"}


def photo_bytes() -> dict:
    from PIL import Image
    import pillow_heif
    pillow_heif.register_heif_opener()
    out = {}
    for rel in PHOTOS:
        path = C_ROOT / "data" / "phone" / rel
        if path.suffix.lower() == ".heic":
            buf = io.BytesIO()
            with Image.open(path) as im:
                im.convert("RGB").save(buf, format="JPEG", quality=95, exif=im.getexif())
            out[rel] = buf.getvalue()
        else:
            out[rel] = path.read_bytes()
    return out


class _Resp:
    status_code = 200

    def json(self):
        return {"id": USER}


def old_route_values(photos: dict) -> dict:
    """POST each photo to the old C route; -> {photo: measured}."""
    os.environ.update(ENV)
    sys.path.insert(0, str(OLD_APP))
    cwd = os.getcwd()
    work = tempfile.mkdtemp()                # the old app reads farm_env.bat from its cwd: never from its folder here
    os.makedirs(os.path.join(work, "static"))  # it mounts ./static at import
    os.chdir(work)
    try:
        from fastapi.testclient import TestClient
        import measure
        import main
        current = {}
        measure.HTTP_GET = lambda *a, **k: _Resp()
        measure.FETCH = lambda settings, path, token: current["raw"]
        client = TestClient(main.app)
        out = {}
        for rel, raw in photos.items():
            current["raw"] = raw
            r = client.post("/api/v1/measure", headers=TOKEN,
                            json={"photo_path": f"{USER}/plant/x.jpg", "plant_id": "p"})
            assert r.status_code == 200, (rel, r.status_code, r.text)
            out[rel] = r.json()["measured"]
        return out
    finally:
        os.chdir(cwd)


def d_route_values(photos: dict) -> dict:
    """POST each photo to the D route /v1/measure; -> {photo: measured}."""
    os.environ.update(ENV)
    sys.path.insert(0, str(D_ROOT))
    from fastapi.testclient import TestClient
    from api.measure_route import load_measurer
    from api.scan_engine import build_app
    from api.supabase_auth import AuthSettings

    measurer, error = load_measurer()
    assert measurer is not None, error
    current = {}
    app = build_app(AuthSettings.from_env(), require_user=lambda authorization=None: USER,
                    fetch_photo=lambda path, token: current["raw"], measurer=measurer)
    client = TestClient(app)
    out = {}
    for rel, raw in photos.items():
        current["raw"] = raw
        r = client.post("/v1/measure", headers=TOKEN, json={"photo_path": f"{USER}/plant/x.jpg", "plant_id": "p"})
        assert r.status_code == 200, (rel, r.status_code, r.text)
        out[rel] = r.json()["measured"]
    return out


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "old"
    values = (old_route_values if which == "old" else d_route_values)(photo_bytes())
    Path(sys.argv[2]).write_text(json.dumps(values, ensure_ascii=False, indent=1, sort_keys=True) + chr(10),
                                 encoding="utf-8")   # a file, not stdout: the old app prints to stdout
