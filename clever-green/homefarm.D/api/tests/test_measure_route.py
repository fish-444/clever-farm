"""POST /v1/measure on the D server (R1 WP1) and the leaf-stage switch (R1 WP3). No weights, no network.

The analyse code is the shared homefarm.C package (HOMEFARM_C_PATH, default ../homefarm.C); the detectors are fakes.
Run from homefarm.D:  python -m pytest api/tests -q
"""

import io
import os
import sys
import threading
from pathlib import Path

import pytest
from fastapi import Header, HTTPException
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from api import measure_route  # noqa: E402
from api.scan_engine import MSG_NOT_READY, build_app  # noqa: E402
from api.scan_stub import MSG_FOREIGN_PHOTO  # noqa: E402
from api.supabase_auth import AuthSettings  # noqa: E402

try:
    colour_post, photo, service, v14 = measure_route._import_shared()
except ImportError as exc:  # homefarm.C not next to D and HOMEFARM_C_PATH not set: skip, do not break collection
    pytest.skip(f"homefarm.C measure code not found: {exc}", allow_module_level=True)

USER = "11111111-2222-3333-4444-555555555555"
SETTINGS = AuthSettings(supabase_url="https://example.supabase.co", publishable_key="k", allowed_origins=[])
GOOD = {"Authorization": "Bearer good"}
BODY = {"photo_path": f"{USER}/plant/a.jpg", "plant_id": "p-1", "crop": "alocasia"}
# The same set the C route test checks (homefarm.C alocasia-farm/test_measure.py MEASURED).
MEASURED = {"leaf_count", "size_class", "canopy_cm", "leaf_max_cm",
            "colour_box_rgb", "colour_box_leaves", "colour_box_of", "colour_box_via"}


def _photo(size=(640, 480)) -> bytes:
    im = Image.new("RGB", size, (120, 100, 80))
    d = ImageDraw.Draw(im)
    for x, y in ((250, 200), (330, 240), (400, 280)):
        d.ellipse([x - 60, y - 45, x + 60, y + 45], fill=(40, 130, 60))
    buf = io.BytesIO()
    im.save(buf, format="JPEG")
    return buf.getvalue()


def _require_user(authorization=Header(default=None)):
    if authorization != "Bearer good":
        raise HTTPException(status_code=401, detail="로그인이 필요해요")
    return USER


class _Model:
    """A registered-detector stand-in: fixed boxes, the name / version the response reports."""

    def __init__(self, name, boxes):
        self.name, self.version, self.entry = name, "v1", {"files": [{"role": "final model", "sha256": "ab" * 32}]}
        self.info = {"status": "cv_only", "classes": None}
        self._boxes = boxes

    def detect(self, image):
        return {"boxes": [dict(b) for b in self._boxes]}


def _box(cls, x1, y1, x2, y2, conf=0.9):
    return {"cls": cls, "conf": conf, "x1": x1, "y1": y1, "x2": x2, "y2": y2, "area": (x2 - x1) * (y2 - y1)}


CANOPY = _Model("canopy_detector_v14", [_box("canopy", 170, 140, 480, 340)])
LEAVES = _Model("leaf_box_detector_v14", [_box("leaf", 190, 155, 310, 245), _box("leaf", 270, 195, 390, 285),
                                           _box("leaf", 340, 235, 460, 325)])


class _BoomStage:
    name, api_key = "boom", ""

    def detect(self, image):
        raise ConnectionError("network down")


def _measurer(monkeypatch, stage=None, status=None, why=""):
    """A real Measurer (shared code) whose v14 weights are the fakes above and whose stage provider is given."""
    m = measure_route.Measurer.__new__(measure_route.Measurer)
    m.photo, m.service = photo, service
    m.local = v14.LocalV14Detector.__new__(v14.LocalV14Detector)
    _init_local(m.local)
    m.join = v14.StageJoinDetector(m.local, stage, why, status or ("ok" if stage else "off"))
    m.enrich = True
    m.top, m.stage = colour_post.EnhancedDetector(m.local), colour_post.EnhancedDetector(m.join)
    m.cam_height_cm = 0.0
    m.lock = threading.Lock()
    return m


def _init_local(local):
    """What LocalV14Detector.__init__ sets, with the fake models (no registry, no weights)."""
    models = [CANOPY, LEAVES]
    local.models = models
    local.model_info = [{"model_name": x.name, "model_version": x.version} for x in models]
    local.name = "phone_analysis · fake"
    local._last = (None, None)
    local.last_dropped = []


def _client(measurer, raw=None, measurer_error=None):
    calls = []
    app = build_app(SETTINGS, require_user=_require_user,
                    fetch_photo=lambda path, token: calls.append((path, token)) or (raw if raw is not None else _photo()),
                    measurer=measurer, measurer_error=measurer_error)
    return TestClient(app), calls


# ---------------------------------------------------------------- WP1: contract and refusals

def test_returns_the_c_contract(monkeypatch):
    client, calls = _client(_measurer(monkeypatch))
    r = client.post("/v1/measure", json=BODY, headers=GOOD)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["schema"] == "homefarm-c-plant-measure-1"
    assert set(out["measured"]) == MEASURED
    assert out["measured"]["leaf_count"] == 3
    assert out["plant_id"] == "p-1" and out["photo"] == BODY["photo_path"]
    assert out["photo_size"] == {"w": 640, "h": 480}
    assert out["engine"]["name"] == "phone_analysis"
    assert out["engine"]["canopy"].startswith("canopy_detector_v14 v1 (abababab)")
    assert out["stage_status"] == "off"
    assert calls == [(BODY["photo_path"], "good")]          # read as the caller, with their token


def test_needs_login(monkeypatch):
    client, calls = _client(_measurer(monkeypatch))
    assert client.post("/v1/measure", json=BODY).status_code == 401
    assert client.post("/v1/measure", json=BODY, headers={"Authorization": "Bearer bad"}).status_code == 401
    assert calls == []


@pytest.mark.parametrize("path", ["99999999-0000-0000-0000-000000000000/plant/a.jpg", f"{USER}/../other/a.jpg"])
def test_only_own_photos(monkeypatch, path):
    client, calls = _client(_measurer(monkeypatch))
    r = client.post("/v1/measure", json={**BODY, "photo_path": path}, headers=GOOD)
    assert r.status_code == 403 and r.json()["detail"] == MSG_FOREIGN_PHOTO
    assert calls == []


def test_models_missing_answers_503():
    client, calls = _client(None, measurer_error="weights do not match the registry sha256")
    r = client.post("/v1/measure", json=BODY, headers=GOOD)
    assert r.status_code == 503 and r.json()["detail"] == MSG_NOT_READY
    assert client.get("/health").json()["measure"] == {"ok": False, "error": "weights do not match the registry sha256"}


def test_photo_errors(monkeypatch):
    client, _ = _client(_measurer(monkeypatch), raw=b"not a photo")
    assert client.post("/v1/measure", json=BODY, headers=GOOD).status_code == 422
    monkeypatch.setattr(service, "MAX_PIXELS", 100)
    client, _ = _client(_measurer(monkeypatch))
    assert client.post("/v1/measure", json=BODY, headers=GOOD).status_code == 413


def test_cors_allows_only_listed_origins(monkeypatch):
    settings = AuthSettings(supabase_url="https://example.supabase.co", publishable_key="k",
                            allowed_origins=["http://localhost:3000"])
    app = build_app(settings, require_user=_require_user, fetch_photo=lambda p, t: _photo(),
                    measurer=_measurer(monkeypatch))
    client = TestClient(app)
    ok = client.options("/v1/measure", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"})
    bad = client.options("/v1/measure", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert "access-control-allow-origin" not in bad.headers


def test_no_alocasia_farm_and_no_farm_engine():
    """The D route and the shared code it runs read neither the old app nor its engine switch."""
    shared = measure_route.c_path() / "phone_analysis" / "measure"
    for f in [Path(measure_route.__file__), *shared.glob("*.py")]:
        text = f.read_text(encoding="utf-8")
        assert "FARM_ENGINE" not in text, f
        assert "import main" not in text and "farm.db" not in text and "PHOTO_DIR" not in text, f


# ---------------------------------------------------------------- WP3: stage provider switch

def test_stage_provider_off(monkeypatch):
    monkeypatch.setenv("LEAF_STAGE_PROVIDER", "off")
    det, status, _ = v14.stage_detector()
    assert det is None and status == "off"
    monkeypatch.setenv("LEAF_STAGE_PROVIDER", "bogus")             # unknown -> off
    assert v14.stage_detector()[1] == "off"


def test_stage_provider_default_is_local(monkeypatch):
    monkeypatch.delenv("LEAF_STAGE_PROVIDER", raising=False)
    assert v14.stage_provider() == "local"


def test_stage_model_missing_at_start(monkeypatch, tmp_path):
    monkeypatch.setenv("LEAF_STAGE_PROVIDER", "local")
    monkeypatch.setattr(v14, "LEAF_STAGE_WEIGHTS", str(tmp_path / "missing.pt"))
    monkeypatch.setattr(v14, "_LOCAL_CLASSIFIER", {})
    det, status, why = v14.stage_detector()
    assert det is None and status == "model_missing" and why


@pytest.mark.skipif(not os.path.isfile(v14.LEAF_STAGE_WEIGHTS), reason="leaf-stage weights not on this machine")
def test_local_stage_keeps_the_measured_values(monkeypatch):
    """local: 200, stage_status ok, and the measured values are the same as with the provider off."""
    monkeypatch.setenv("LEAF_STAGE_PROVIDER", "local")
    det, status, why = v14.stage_detector()
    assert status == "ok"
    staged = _client(_measurer(monkeypatch, stage=det, status=status, why=why))[0].post("/v1/measure", json=BODY, headers=GOOD)
    plain = _client(_measurer(monkeypatch))[0].post("/v1/measure", json=BODY, headers=GOOD)
    assert staged.status_code == 200 and staged.json()["stage_status"] == "ok"
    assert staged.json()["measured"] == plain.json()["measured"]
    assert set(staged.json()) == set(plain.json())                # response shape unchanged


def test_stage_no_key(monkeypatch):
    monkeypatch.setenv("LEAF_STAGE_PROVIDER", "roboflow")
    monkeypatch.setenv(v14.STAGE_KEY_ENV, "  ")
    det, status, why = v14.stage_detector()
    assert det is None and status == "no_key" and v14.STAGE_KEY_ENV in why


def test_stage_network_error_at_start(monkeypatch):
    monkeypatch.setenv("LEAF_STAGE_PROVIDER", "roboflow")
    monkeypatch.setenv(v14.STAGE_KEY_ENV, "test-key-not-real")
    monkeypatch.setattr(v14, "roboflow_reachable", lambda: (False, "네트워크/프록시 (ConnectError)"))
    det, status, _ = v14.stage_detector()
    assert det is None and status == "network_error"


@pytest.mark.parametrize("stage, status, expected", [(None, "off", "off"), (None, "no_key", "no_key"),
                                                     (None, "network_error", "network_error"),
                                                     (None, "model_missing", "model_missing"),
                                                     (_BoomStage(), "ok", "network_error")])
def test_measurement_survives_without_stage(monkeypatch, stage, status, expected):
    """Key missing, network failing (at start or on this photo) or provider off: 200, values present, stage_status set."""
    client, _ = _client(_measurer(monkeypatch, stage=stage, status=status))
    r = client.post("/v1/measure", json=BODY, headers=GOOD)
    assert r.status_code == 200, r.text
    assert r.json()["measured"]["leaf_count"] == 3
    assert r.json()["stage_status"] == expected
