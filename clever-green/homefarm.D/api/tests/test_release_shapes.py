"""Registration release: release switch, shape step, finder switch.  pytest api/tests/test_release_shapes.py"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from api.measure_route import c_path  # noqa: E402
from api.scan_engine import ModelsMissing, YoloEngine, build_app  # noqa: E402
from api.shape_route import Shapes  # noqa: E402
from api.tests.test_scan_engine import GOOD, SETTINGS, USER, FakeEngine, body, fake_user, full_grid, jpeg  # noqa: E402

PHOTO = f"{USER}/gh/2026-12/a.jpg"
MODELS = Path(os.environ.get("CG_MODELS_DIR") or "C:/homefarm_data/clever_green_models")
PLANT_FINDER = Path(os.environ.get("CG_PLANT_FINDER_PT")
                    or "C:/homefarm_data/homefarm_d_work/finder_shape_261209/kaggle_plant_finder_v1/run/train/weights/last.pt")
SHELF = ROOT / "mockup" / "demo" / "photos" / "shelf_example.jpg"


def app_client(**kw):
    return TestClient(build_app(SETTINGS, engine=FakeEngine(full_grid()), require_user=fake_user,
                                fetch_photo=lambda path, token: jpeg(), **kw))


# ---- release switch


def test_registration_release_has_no_measure_route():
    reg, full = app_client(release="registration"), app_client(release="full")
    req = {"photo_path": PHOTO, "plant_id": "p"}
    assert reg.post("/v1/measure", headers=GOOD, json=req).status_code == 404
    assert full.post("/v1/measure", headers=GOOD, json=req).status_code == 503  # mounted, no measurer in this test
    assert reg.post("/v1/scan", headers=GOOD, json=body()).status_code == 200
    assert reg.get("/health").json()["release"] == "registration"


def test_registration_release_never_imports_the_measure_code():
    """SAM / Roboflow live behind phone_analysis.measure: the registration server must not import any of it."""
    code = ("import os, sys; sys.path.insert(0, os.getcwd());"
            "from api.run_server import real_app; from api.supabase_auth import AuthSettings;"
            "real_app(AuthSettings(supabase_url='https://example.supabase.co', publishable_key='k', allowed_origins=[]));"
            "bad = [m for m in sys.modules if m.split('.')[0] in ('phone_analysis', 'sam2', 'segment_anything', "
            "'roboflow', 'inference_sdk', 'open_clip')]; print('BAD', bad)")
    env = {**os.environ, "CG_RELEASE": "registration", "CG_MODELS_DIR": ""}
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
    assert "BAD []" in out.stdout, out.stdout + out.stderr


def test_registration_release_does_not_count_leaves_unless_asked(monkeypatch):
    import api.run_server as rs
    import api.scan_engine as se
    seen = []
    monkeypatch.setattr(se, "load_engine", lambda models, finder, leaf: (seen.append(leaf), (None, "x", 0.0))[1])
    for release, env, want in (("registration", None, False), ("full", None, True), ("registration", "on", True), ("full", "off", False)):
        monkeypatch.setenv("CG_RELEASE", release)
        monkeypatch.delenv("SCAN_LEAF_COUNT", raising=False) if env is None else monkeypatch.setenv("SCAN_LEAF_COUNT", env)
        rs.real_app(SETTINGS)
        assert seen[-1] is want, (release, env)


# ---- shape step


def probe(tmp_path, classes=("broad_leaf", "fern", "rosette", "unknown_cone")):
    f = tmp_path / "shape_probe.npz"
    np.savez(f, coef=np.eye(len(classes), dtype=np.float32) * 8, intercept=np.zeros(len(classes), np.float32),
             classes=np.array(classes))
    return f


def suggester(tmp_path, embed):
    root = str(c_path())
    if root not in sys.path:
        sys.path.append(root)
    return pytest.importorskip("phone_analysis.shape_suggest").ShapeSuggester(probe(tmp_path), embed=embed)


def shape_body(n=2):
    return {"photo_path": PHOTO, "items": [{"item_id": str(i + 1), "box": [10 + i, 10, 200, 200]} for i in range(n)]}


def test_shapes_auto_above_cut_and_null_below(tmp_path):
    sure, unsure = [1, 0, 0, 0], [0.01, 0.0, 0.0, 0.0]  # softmax top = 0.999 and 0.27
    s = suggester(tmp_path, lambda pils: np.array([sure, unsure][:len(pils)], dtype=np.float32))
    c = app_client(shapes=Shapes(None, suggester=s))
    first = c.post("/v1/scan/scan-1/shapes", headers=GOOD, json=shape_body()).json()
    assert first["shape_status"] == "ok" and first["scan_id"] == "scan-1"
    a, b = first["items"]
    assert a["item_id"] == "1" and a["shape_auto"] == "broad_leaf" and a["shape_top3"][0]["score"] >= 0.5
    assert b["shape_auto"] is None and len(b["shape_top3"]) == 3 and b["shape_top3"][0]["score"] < 0.5
    assert c.post("/v1/scan/scan-1/shapes", headers=GOOD, json=shape_body()).json() == first  # same crops, same answer


def test_shapes_model_missing_gives_null_shapes_and_scan_still_works(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({"models": [
        {"role": "shape_probe", "name": "shape_probe_v2", "version": "v2", "file": "shape_probe.npz", "sha256": "0" * 64}]}))
    probe(tmp_path)  # the file is there but its sha256 is not the manifest's
    for holder in (None, Shapes(None), Shapes(str(tmp_path))):
        c = app_client(shapes=holder)
        out = c.post("/v1/scan/s/shapes", headers=GOOD, json=shape_body()).json()
        assert out["shape_status"] == "model_missing" and out["shape_model"] is None
        assert all(it["shape_auto"] is None and it["shape_top3"] == [] for it in out["items"])
        assert c.post("/v1/scan", headers=GOOD, json=body()).status_code == 200


def test_shapes_embed_in_chunks_and_a_failure_is_model_missing_not_500(tmp_path):
    sizes = []
    s = suggester(tmp_path, lambda pils: (sizes.append(len(pils)), np.tile([1, 0, 0, 0], (len(pils), 1)).astype(np.float32))[1])
    c = app_client(shapes=Shapes(None, suggester=s))
    out = c.post("/v1/scan/s/shapes", headers=GOOD, json=shape_body(40)).json()
    assert out["shape_status"] == "ok" and len(out["items"]) == 40 and max(sizes) <= 16 and sum(sizes) == 40

    def boom(pils):
        raise MemoryError("no room")
    holder = Shapes(None, suggester=suggester(tmp_path, boom))
    out = app_client(shapes=holder).post("/v1/scan/s/shapes", headers=GOOD, json=shape_body()).json()
    assert out["shape_status"] == "model_missing" and holder.describe()["error"] == "no room"


def test_shapes_refuses_a_box_that_is_not_a_number():
    for bad in ("NaN", "Infinity"):
        raw = json.dumps(shape_body()).replace("[10, 10, 200, 200]", f"[{bad}, 10, 200, 200]")
        r = app_client().post("/v1/scan/s/shapes", headers={**GOOD, "Content-Type": "application/json"}, content=raw)
        assert r.status_code == 422, bad


def test_a_broken_manifest_never_stops_the_server(tmp_path):
    for text in ("{not json", "[]", '{"models": [1]}'):
        (tmp_path / "manifest.json").write_text(text)
        assert Shapes(str(tmp_path)).ready() is None
        with pytest.raises(ModelsMissing):
            YoloEngine(tmp_path, "v14", False)


def test_health_is_503_when_the_finder_is_not_loaded():
    c = TestClient(build_app(SETTINGS, engine=None, engine_error="x", require_user=fake_user))
    r = c.get("/health")
    assert r.status_code == 503 and r.json()["ok"] is False


def test_shapes_refuses_paths_outside_the_own_folder():
    c = app_client()
    for path in (f"{USER}/../x.jpg", f"{USER}/a/./b.jpg", f"{USER}//a.jpg", f"{USER}/a b.jpg", f"{USER}/%2e%2e/a.jpg", USER):
        assert c.post("/v1/scan/s/shapes", headers=GOOD, json={**shape_body(), "photo_path": path}).status_code == 403, path


def test_shapes_refuses_another_users_photo_and_needs_login():
    c = app_client()
    other = {**shape_body(), "photo_path": "22222222-2222-2222-2222-222222222222/gh/a.jpg"}
    assert c.post("/v1/scan/s/shapes", headers=GOOD, json=other).status_code == 403
    assert c.post("/v1/scan/s/shapes", json=shape_body()).status_code == 401


def test_probe_classes_all_have_a_3d_shape_in_the_web_map(tmp_path):
    """Names the real probe may output must be shape keys of crop_shape_map.json (checked when the file is there)."""
    shapes = {s["shape_key"] for s in json.loads((ROOT / "web/lib/scan/crop_shape_map.json").read_text(encoding="utf-8"))["shapes"]}
    real = MODELS / "shape_probe_v2" / "shape_probe.npz"
    if not real.is_file():
        pytest.skip("shape_probe_v2 is not in CG_MODELS_DIR yet")
    classes = {str(c) for c in np.load(real, allow_pickle=False)["classes"]}
    assert classes <= shapes, sorted(classes - shapes)


def test_shapes_with_the_real_embedding_model_from_local_files(tmp_path, monkeypatch):
    """BioCLIP 2 from CG_MODELS_DIR with the network switched off; the probe here is a stand-in with made-up weights."""
    if not (c_path() / "phone_analysis" / "shape_suggest.py").is_file():
        pytest.skip("homefarm.C shape code not found (HOMEFARM_C_PATH)")
    embed = next((e for e in json.loads((MODELS / "manifest.json").read_text(encoding="utf-8"))["models"]
                  if e["role"] == "shape_embed"), None)
    if embed is None or not (MODELS / embed["dir"] / "open_clip_model.safetensors").is_file():
        pytest.skip("BioCLIP 2 is not in CG_MODELS_DIR")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    classes = ("broad_leaf", "fern", "rosette", "unknown_cone")
    np.savez(tmp_path / "p.npz", coef=np.random.default_rng(0).normal(size=(4, 768)).astype(np.float32),
             intercept=np.zeros(4, np.float32), classes=np.array(classes))
    sha = hashlib.sha256((tmp_path / "p.npz").read_bytes()).hexdigest()
    entries = [{"role": "shape_probe", "name": "stand_in", "version": "v0", "file": "p.npz", "sha256": sha},
               {**embed, "dir": str(MODELS / embed["dir"])}]
    (tmp_path / "manifest.json").write_text(json.dumps({"models": entries}))
    holder = Shapes(str(tmp_path))
    out = app_client(shapes=holder).post("/v1/scan/s/shapes", headers=GOOD, json=shape_body()).json()
    assert out["shape_status"] == "ok" and out["shape_model"] == "stand_in v0", holder.describe()
    assert all(len(it["shape_top3"]) == 3 and {s["shape"] for s in it["shape_top3"]} <= set(classes) for it in out["items"])
    # a changed file is refused, never loaded
    bad = {**embed, "dir": str(MODELS / embed["dir"]), "files": {**embed["files"], "open_clip_config.json": "0" * 64}}
    (tmp_path / "manifest.json").write_text(json.dumps({"models": [entries[0], bad]}))
    assert Shapes(str(tmp_path)).ready() is None


# ---- finder switch (real weights; skipped where they are not on the machine)


def models_dir(tmp_path, with_plant_finder):
    src = json.loads((MODELS / "manifest.json").read_text(encoding="utf-8"))["models"]
    entries = [e for e in src if e["role"] in ("canopy", "leaf")]
    for e in entries:
        (tmp_path / e["file"]).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(MODELS / e["file"], tmp_path / e["file"])
    if with_plant_finder:
        (tmp_path / "plant_finder_v1").mkdir()
        shutil.copy(PLANT_FINDER, tmp_path / "plant_finder_v1" / "last.pt")
        entries.append({"role": "plant_finder", "name": "plant_finder_v1", "version": "v1", "file": "plant_finder_v1/last.pt",
                        "sha256": hashlib.sha256(PLANT_FINDER.read_bytes()).hexdigest(),
                        "imgsz": 1024, "confidence": 0.25, "iou": 0.5, "max_det": 50})
    (tmp_path / "manifest.json").write_text(json.dumps({"models": entries}), encoding="utf-8")
    return tmp_path


needs_weights = pytest.mark.skipif(not (MODELS / "manifest.json").is_file() or not PLANT_FINDER.is_file(),
                                   reason="model weights are not on this machine")


@needs_weights
def test_finder_switch_gives_the_same_box_format(tmp_path):
    image = Image.open(SHELF).convert("RGB")
    d = models_dir(tmp_path, with_plant_finder=True)
    answers = {}
    for finder in ("v14", "plant_finder"):
        engine = YoloEngine(d, finder, leaf_count=False)
        dets, leaves = engine.detect(image)
        assert leaves is None and engine.describe()["finder"] == finder and set(engine.models) == {engine.finder_role}
        assert dets, finder
        for det in dets:
            x0, y0, x1, y1 = det.box
            assert 0 <= x0 < x1 <= image.width + 1 and 0 <= y0 < y1 <= image.height + 1 and 0 < det.conf <= 1
        answers[finder] = len(dets)
    print("boxes on shelf_example.jpg:", answers)


@needs_weights
def test_plant_finder_without_a_manifest_entry_is_an_error_not_a_fallback(tmp_path):
    with pytest.raises(ModelsMissing):
        YoloEngine(models_dir(tmp_path, with_plant_finder=False), "plant_finder")
    with pytest.raises(ModelsMissing):
        YoloEngine(tmp_path, "something_else")


# ---- finder per photo (D113, D115): both kinds -> plant finder for now; no plant_kind -> SCAN_FINDER

class KindEngine(FakeEngine):
    def __init__(self, dets, missing=False):
        super().__init__(dets)
        self.asked, self.missing = [], missing

    def detect(self, image, finder=None):
        self.asked.append(finder)
        if self.missing and finder == "plant_finder":
            raise ModelsMissing("no manifest entry for 'plant_finder'")
        return self.dets, []


def test_plant_kind_picks_the_finder_for_this_photo_only():
    engine = KindEngine(full_grid())
    c = TestClient(build_app(SETTINGS, engine=engine, require_user=fake_user, fetch_photo=lambda path, token: jpeg()))
    finders = [c.post("/v1/scan", headers=GOOD, json={**body(), **kind}).json()["engine"].get("finder")
               for kind in ({"plant_kind": "foliage"}, {"plant_kind": "other"}, {})]
    assert finders == ["plant_finder", "plant_finder", None] and engine.asked == ["plant_finder", "plant_finder", None]
    assert c.post("/v1/scan", headers=GOOD, json={**body(), "plant_kind": "tree"}).status_code == 422


def test_plant_kind_without_that_finder_is_503_not_another_finder():
    engine = KindEngine(full_grid(), missing=True)
    c = TestClient(build_app(SETTINGS, engine=engine, require_user=fake_user, fetch_photo=lambda path, token: jpeg()))
    assert c.post("/v1/scan", headers=GOOD, json={**body(), "plant_kind": "other"}).status_code == 503
    assert c.post("/v1/scan", headers=GOOD, json=body()).status_code == 200  # no plant_kind = SCAN_FINDER


@needs_weights
def test_the_other_finder_loads_on_first_use(tmp_path):
    image = Image.open(SHELF).convert("RGB")
    engine = YoloEngine(models_dir(tmp_path, with_plant_finder=True), "v14", leaf_count=False)
    assert set(engine.models) == {"canopy"}
    assert len(engine.detect(image, "plant_finder")[0]) != len(engine.detect(image)[0])  # 6 vs 1 on this photo
    assert set(engine.models) == {"canopy", "plant_finder"}
    with pytest.raises(ModelsMissing):
        YoloEngine(models_dir(tmp_path / "x", with_plant_finder=False), "v14", leaf_count=False).detect(image, "plant_finder")


# ---- Cloud Run image (prompt 8): only the models in use are shipped


@needs_weights
def test_engine_starts_with_only_the_plant_finder_and_checks_its_sha256(tmp_path):
    d = models_dir(tmp_path, with_plant_finder=True)
    manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    only = [e for e in manifest["models"] if e["role"] == "plant_finder"]
    for e in manifest["models"]:
        if e["role"] != "plant_finder":
            (d / e["file"]).unlink()  # the image has no canopy / leaf weights
    (d / "manifest.json").write_text(json.dumps({"models": only}), encoding="utf-8")
    assert set(YoloEngine(d, "plant_finder", leaf_count=False).models) == {"plant_finder"}
    with pytest.raises(ModelsMissing, match="no manifest entry"):
        YoloEngine(d, "v14", leaf_count=False)  # not shipped: an error, not a silent fallback
    (d / "manifest.json").write_text(json.dumps({"models": [{**only[0], "sha256": "0" * 64}]}), encoding="utf-8")
    with pytest.raises(ModelsMissing, match="sha256"):
        YoloEngine(d, "plant_finder", leaf_count=False)
    (d / "manifest.json").write_text(json.dumps({"models": only * 2}), encoding="utf-8")
    with pytest.raises(ModelsMissing, match="more than one"):
        YoloEngine(d, "plant_finder", leaf_count=False)


@needs_weights
def test_the_other_finder_is_sha256_checked_when_it_loads_on_first_use(tmp_path):
    d = models_dir(tmp_path, with_plant_finder=True)
    engine = YoloEngine(d, "plant_finder", leaf_count=False)
    canopy = next(e for e in engine.entries if e["role"] == "canopy")
    (d / canopy["file"]).write_bytes(b"swapped")
    with pytest.raises(ModelsMissing, match="sha256"):
        engine.detect(Image.open(SHELF).convert("RGB"), "v14")


def test_shapes_preload_switch_takes_only_known_values(monkeypatch):
    from api.run_server import real_app

    monkeypatch.setenv("CG_RELEASE", "registration")
    monkeypatch.setenv("CG_MODELS_DIR", "")
    monkeypatch.setenv("CG_SHAPES_PRELOAD", "sometimes")
    with pytest.raises(SystemExit, match="CG_SHAPES_PRELOAD"):
        real_app(SETTINGS)
    monkeypatch.setenv("CG_SHAPES_PRELOAD", "block")  # no models: starts, says why in /health, shapes model_missing
    health = TestClient(real_app(SETTINGS)).get("/health").json()
    assert health["ok"] is False and health["shapes"]["loaded"] is False and health["shapes"]["error"]


def test_stage_folder_holds_only_the_listed_files(tmp_path):
    sys.path.insert(0, str(ROOT / "deploy" / "cloudrun"))
    import stage

    models, c = tmp_path / "m", tmp_path / "c"
    files = {"plant_finder_v1/last.pt": b"pf", "shape_probe_v2/shape_probe.npz": b"probe", "bioclip2/w.safetensors": b"clip",
             "leaf_box_detector_v14/last.pt": b"leaf", "shape_probe_v2/shape_suggester.json": b"{}",
             "shape_probe_v2/notes.json": b"{}"}
    for rel, data in files.items():
        (models / rel).parent.mkdir(parents=True, exist_ok=True)
        (models / rel).write_bytes(data)
    digest = lambda rel: hashlib.sha256(files[rel]).hexdigest()  # noqa: E731
    entries = [{"role": "plant_finder", "file": "plant_finder_v1/last.pt", "sha256": digest("plant_finder_v1/last.pt")},
               {"role": "leaf", "file": "leaf_box_detector_v14/last.pt", "sha256": digest("leaf_box_detector_v14/last.pt")},
               {"role": "shape_probe", "file": "shape_probe_v2/shape_probe.npz", "sha256": digest("shape_probe_v2/shape_probe.npz")},
               {"role": "shape_embed", "dir": "bioclip2", "files": {"w.safetensors": digest("bioclip2/w.safetensors")}}]
    (models / "manifest.json").write_text(json.dumps({"models": entries}), encoding="utf-8")
    for name in stage.C_FILES + ["phone_analysis/measure/secret_like.py", "api.txt"]:
        (c / name).parent.mkdir(parents=True, exist_ok=True)
        (c / name).write_text("x", encoding="utf-8")
    got = stage.stage(c, models, tmp_path / "out")
    assert not [f for f in got["files"] if "leaf" in f or "notes" in f or "measure/" in f or f.endswith(("api.txt", ".env", ".env.local"))]
    assert {"models/plant_finder_v1/last.pt", "models/bioclip2/w.safetensors", "models/shape_probe_v2/shape_suggester.json",
            "app/c/phone_analysis/shape_suggest.py", "app/api/run_server.py", "Dockerfile"} <= set(got["files"])
    shipped = json.loads((tmp_path / "out/models/manifest.json").read_text(encoding="utf-8"))["models"]
    assert sorted(e["role"] for e in shipped) == ["plant_finder", "shape_embed", "shape_probe"]
    entries[0]["sha256"] = "0" * 64
    (models / "manifest.json").write_text(json.dumps({"models": entries}), encoding="utf-8")
    with pytest.raises(SystemExit, match="sha256"):
        stage.stage(c, models, tmp_path / "out2")
