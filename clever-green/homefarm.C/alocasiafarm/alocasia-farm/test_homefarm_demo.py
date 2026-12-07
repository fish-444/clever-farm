"""homefarm.C 시연 엔진 테스트 (네트워크·키·GPU 불필요 — 탐지기와 로보플로우는 가짜로 바꿔 끼운다)

실행:  python test_homefarm_demo.py

확인하는 것:
  · FARM_ENGINE 이 없으면 예전 동작 그대로다 (엔진 순서, 식물 기록의 칸)
  · 로컬 탐지기 약속: 사진 픽셀 좌표, model_name / model_version, 같은 사진은 한 번만 추론
  · 단계는 로보플로우가, 잎 수는 로컬 탐지기가 낸다. 로보플로우가 안 되면 단계만 비고 앱은 돈다
  · 토마토는 화방 제공자로만 가고 알로카시아 잎 탐지기를 부르지 않는다
  · 키 없음 / API 오류 / 가중치 없음 → "연결 안 됨" 또는 "데모 (가짜 상자)" 로 내려가고 멈추지 않는다
  · 키가 저장된 파일과 화면 출력 어디에도 남지 않는다
  · 작물 기본값과 예전 백업 복원, EXIF 회전, 실행 스크립트
"""

import asyncio
import base64
import contextlib
import importlib
import io
import json
import os
import re
import sys
import tempfile

from PIL import Image, ImageDraw

os.environ["FARM_DB"] = ""
os.environ["PHOTO_DIR"] = ""

HERE = os.path.dirname(os.path.abspath(__file__))
KEY_TOMATO = "TomatoKeyForTests0123"
KEY_ALOCASIA = "AlocasiaKeyForTest456"
ENV_KEYS = ("FARM_DB", "PHOTO_DIR", "FARM_SNAPSHOT_DIR", "FARM_ENGINE", "HOMEFARM_C_ROOT",
            "ROBOFLOW_API_KEY", "ROBOFLOW_API_KEY_ALOCASIA", "FARM_LEAF_MASK", "FARM_ORGAN")


class _Upload:
    content_type = "image/jpeg"

    def __init__(self, raw):
        self._raw = raw

    async def read(self):
        return self._raw


def _photo(size=(640, 480), exif_orientation=None) -> bytes:
    im = Image.new("RGB", size, (120, 100, 80))
    d = ImageDraw.Draw(im)
    for x, y in ((150, 140), (330, 220), (470, 330)):
        d.ellipse([x - 70, y - 50, x + 70, y + 50], fill=(40, 130, 60))
    buf = io.BytesIO()
    if exif_orientation:
        exif = Image.Exif()
        exif[274] = exif_orientation
        im.save(buf, format="JPEG", exif=exif)
    else:
        im.save(buf, format="JPEG")
    return buf.getvalue()


def _box(cls, x1, y1, x2, y2, name="fake", conf=0.9):
    return {"cls": cls, "conf": conf, "x1": float(x1), "y1": float(y1), "x2": float(x2), "y2": float(y2),
            "area": float((x2 - x1) * (y2 - y1)), "model_name": name, "model_version": "v1"}


class _FakeModel:
    """phone_analysis.providers.yolo_box.YoloBox 흉내."""

    def __init__(self, name, boxes):
        self.name, self.version, self.boxes, self.calls = name, "v1", boxes, 0
        self.info = {"status": "cv_only", "classes": sorted({b["cls"] for b in boxes})}

    def detect(self, image):
        self.calls += 1
        return {"boxes": [dict(b) for b in self.boxes], "masks": [None] * len(self.boxes), "img_size": image.size}


def _fake_models():
    return [_FakeModel("canopy_detector_v14", [_box("canopy", 60, 40, 580, 440, "canopy_detector_v14")]),
            _FakeModel("leaf_box_detector_v14", [_box("leaf", 80, 90, 220, 190, "leaf_box_detector_v14"),
                                                 _box("leaf", 260, 170, 400, 270, "leaf_box_detector_v14"),
                                                 _box("leaf", 400, 280, 540, 380, "leaf_box_detector_v14")])]


class _FakeStage:
    """7월 로보플로우 탐지기 흉내: 첫 잎은 새순, 둘째 잎은 노엽, 셋째 잎은 못 잡는다. 캐노피도 하나 낸다."""
    name = "workflow · find-old-leaf-and-others"
    api_key = KEY_ALOCASIA

    def __init__(self, fail=None):
        self.fail, self.calls = fail, 0

    def detect(self, image):
        self.calls += 1
        if self.fail:
            raise self.fail
        return [_box("shoot", 84, 92, 222, 188), _box("old", 262, 172, 396, 268),
                _box("canopy", 50, 30, 590, 450)], float(image.width * image.height)


@contextlib.contextmanager
def _app(**env):
    """환경을 잡고 main 을 새로 읽는다. 끝나면 환경과 모듈을 되돌린다."""
    saved_env = {k: os.environ.get(k) for k in ENV_KEYS}
    saved_main = sys.modules.get("main")
    for k in ENV_KEYS:
        os.environ.pop(k, None)
    os.environ.update({"FARM_DB": "", "PHOTO_DIR": "", "ROBOFLOW_API_KEY": " ", "ROBOFLOW_API_KEY_ALOCASIA": " "})
    os.environ.update(env)
    import providers.roboflow_truss_v4 as truss
    truss._REACH.clear()
    truss._REACH.update(ok=True, why="")          # 실제 네트워크는 건드리지 않는다
    try:
        sys.modules.pop("main", None)
        yield importlib.import_module("main")
    finally:
        for mod in {id(x): x for x in (sys.modules.get("main"), saved_main) if x is not None}.values():
            mod.PLANTS.clear(); mod.POTS.clear(); mod.LEAVES.clear(); mod.LEAF_FIXES.clear(); mod.SCANS.clear()
        for k, v in saved_env.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        truss._REACH.clear()
        import providers.phone_analysis as pa
        pa.ENGINE_INFO.clear()
        import providers.leaf_mask as lm
        lm.set_masker(None)
        import providers.organ as org
        org.reset()
        sys.modules.pop("main", None)
        if saved_main is not None:
            sys.modules["main"] = saved_main
            import homefarm_ext
            homefarm_ext._main = saved_main


def _use_fakes(m, stage=None):
    """새로 읽은 main 의 로컬 탐지기를 가짜 모델로 바꾸고, 단계 탐지기를 끼운다."""
    import providers.phone_analysis as pa
    join = pa.ENGINE_INFO["stage"]
    join.local.models = _fake_models()
    join.local._last = (None, None)
    join.stage = stage
    join._key = getattr(stage, "api_key", "")
    return join


@contextlib.contextmanager
def _roboflow(answer):
    """requests.post 를 가짜로 — answer(url, kwargs) 가 응답을 돌려주거나 예외를 던진다."""
    import requests
    real, calls = requests.post, []

    class _Resp:
        def __init__(self, body, code=200):
            self._body, self.status_code, self.ok = body, code, code == 200
            self.text = json.dumps(body)

        def json(self):
            return self._body

    def post(url, **kwargs):
        calls.append((url, kwargs))
        out = answer(url, kwargs)
        return out if isinstance(out, _Resp) else _Resp(out)

    requests.post = post
    try:
        yield calls, _Resp
    finally:
        requests.post = real


def _v4_answer(n_truss=2, conf=0.5):
    preds = [{"x": 100 + 150 * i, "y": 120, "width": 60, "height": 50, "confidence": conf, "class": "truss"}
             for i in range(n_truss)]
    preds += [{"x": 300, "y": 300, "width": 90, "height": 80, "confidence": 0.6, "class": "leaf"},
              {"x": 500, "y": 400, "width": 40, "height": 40, "confidence": 0.05, "class": "truss"}]   # 문턱 아래
    return {"predictions": preds, "image": {"width": 640, "height": 480}}


# ── 예전 동작 ────────────────────────────────────────────────────────────
def test_without_farm_engine_the_app_behaves_as_before():
    with _app() as m:
        assert m.ENGINE_LABEL.split()[0] == "demo", m.ENGINE_LABEL
        import homefarm_ext
        assert homefarm_ext.engine_info()["engine"] == "legacy"
        plant = asyncio.run(m.add_plant(name="예전 방식", file=_Upload(_photo()), pos="A1"))
        added = {"crop", "engine", "model_name", "model_version", "stage_source", "analysed_at",
                 "colour_box_rgb", "prev_scan", "colour_first", "truss_count_visible"}
        assert not (added & set(plant)), added & set(plant)
        assert "growth_log" not in plant                      # 등록만으로는 이력 줄이 생기지 않던 그대로
        m._augment_water(plant)
        assert "잠정 프로필" not in (plant.get("basis") or "")


# ── 로컬 탐지기 약속 ────────────────────────────────────────────────────
def test_local_detector_gives_photo_pixel_boxes_with_model_name_and_version():
    from providers.phone_analysis import LocalV14Detector
    det = LocalV14Detector(models=_fake_models())
    image = Image.open(io.BytesIO(_photo()))
    boxes, area = det.detect(image)
    assert area == 640 * 480
    assert sorted(b["cls"] for b in boxes) == ["canopy", "leaf", "leaf", "leaf"]
    for b in boxes:
        assert {"cls", "conf", "x1", "y1", "x2", "y2", "area", "model_name", "model_version"} <= set(b)
        assert 0 <= b["x1"] < b["x2"] <= 640 and 0 <= b["y1"] < b["y2"] <= 480
        assert b["model_version"] == "v1" and b["stage_source"] == "none"
    assert "canopy_detector_v14 v1" in det.name and "leaf_box_detector_v14 v1" in det.name
    boxes[0]["cls"] = "changed"                              # 받은 쪽이 고쳐도 보관본은 그대로
    again, _ = det.detect(image)
    assert all(b["cls"] != "changed" for b in again)
    assert [m.calls for m in det.models] == [1, 1]            # 같은 사진은 한 번만 추론


def test_stage_comes_from_roboflow_and_leaf_count_from_the_local_detector():
    with _app(FARM_ENGINE="phone_analysis") as m:
        stage = _FakeStage()
        join = _use_fakes(m, stage)
        metrics = m._analyze_file(_photo())
        assert metrics["leaf_count"] == 3                     # 로컬 탐지기의 잎 셋 그대로
        assert (metrics["shoot_count"], metrics["old_count"], metrics["mature_count"]) == (1, 1, 1)
        assert metrics["stage_source"] == "roboflow" and metrics["stage_leaves"] == 2
        assert "Roboflow 7월 모델" in metrics["stage_note"]
        assert metrics["engine"] == "phone_analysis"
        assert metrics["model_name"] == "canopy_detector_v14+leaf_box_detector_v14"
        assert metrics["model_version"] == "v1+v1"
        assert stage.calls == 1 and [x.calls for x in join.local.models] == [1, 1]
        assert join.last["connected"] and join.last["matched"] == 2
        # 상자 안 전경 색
        assert len(metrics["colour_box_rgb"]) == 3 and metrics["colour_box_label"] == "상자 안 전경 · 보정 안 함"
        r, g, b = metrics["colour_box_rgb"]
        assert g > r and g > b, metrics["colour_box_rgb"]     # 초록 잎을 그렸다


def test_history_rows_carry_the_engine_for_photos_and_for_whole_photo_scans():
    with _app(FARM_ENGINE="phone_analysis") as m:
        _use_fakes(m, _FakeStage())
        plant = asyncio.run(m.add_plant(name="이력", file=_Upload(_photo()), pos="C3"))
        again = asyncio.run(m.reanalyze(plant["id"], file=_Upload(_photo())))
        row = again["growth_log"][-1]
        assert row["engine"] == "phone_analysis" and row["model_version"] == "v1+v1" and row["stage_source"] == "roboflow"
        assert "Roboflow 7월 모델" in again["stage_note"] and "_from_photo" not in again
        assert again["prev_scan"]["leaf_count"] == 3
        # 전체 사진 스캔: 앱의 기존 경로대로 모델1(로컬)만 쓴다 → 단계 없음, 엔진은 이력에 남는다
        scan = asyncio.run(m.scan_farm(file=_Upload(_photo()), replace=None, mode="replace"))
        assert scan["count"] >= 1
        for p in scan["plants"]:
            assert p["engine"] == "phone_analysis" and p["stage_source"] == "none" and p["crop"] == "alocasia"
            assert p["growth_log"][-1]["engine"] == "phone_analysis"


def test_when_roboflow_fails_leaves_are_still_counted_and_stage_is_empty():
    with _app(FARM_ENGINE="phone_analysis") as m:
        from fastapi import HTTPException
        _use_fakes(m, _FakeStage(fail=HTTPException(502, f"로보플로우 서버 연결 실패 {KEY_ALOCASIA}")))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            metrics = m._analyze_file(_photo())
        assert metrics["leaf_count"] == 3
        assert metrics["stage_source"] == "none" and metrics["stage_note"] == "단계: 연결 안 됨 — 단계 구분 없음"
        assert KEY_ALOCASIA not in out.getvalue()
        import homefarm_ext
        info = homefarm_ext.engine_info()
        assert info["stage"]["connected"] is False and KEY_ALOCASIA not in json.dumps(info, ensure_ascii=False)


def test_without_the_alocasia_key_there_is_no_stage_detector():
    with _app(FARM_ENGINE="phone_analysis") as m:
        import providers.phone_analysis as pa
        join = pa.ENGINE_INFO["stage"]
        assert join.stage is None and "키 없음" in join.last["reason"]
        _use_fakes(m, None)
        metrics = m._analyze_file(_photo())
        assert metrics["leaf_count"] == 3 and metrics["stage_source"] == "none"


def test_missing_weights_fall_back_to_the_labelled_demo_engine():
    with tempfile.TemporaryDirectory() as empty:
        saved = [p for p in sys.path]
        hidden = {k: sys.modules.pop(k) for k in list(sys.modules) if k == "phone_analysis" or k.startswith("phone_analysis.")}
        try:
            sys.path[:] = [p for p in sys.path if not os.path.isdir(os.path.join(p, "phone_analysis"))]
            with _app(FARM_ENGINE="phone_analysis", HOMEFARM_C_ROOT=empty) as m:
                assert m.ENGINE_LABEL.startswith("데모 (가짜 상자)"), m.ENGINE_LABEL
                import homefarm_ext
                assert homefarm_ext.engine_info()["engine"] == "demo"
                plant = asyncio.run(m.add_plant(name="데모", file=_Upload(_photo()), pos="A1"))
                assert plant["engine"] == "demo" and plant["engine_label"] == "데모 (가짜 상자)"
        finally:
            sys.path[:] = saved
            sys.modules.update(hidden)


# ── 토마토 ───────────────────────────────────────────────────────────────
def test_tomato_goes_to_the_truss_provider_and_never_to_the_leaf_detector():
    with _app(FARM_ENGINE="phone_analysis", ROBOFLOW_API_KEY=KEY_TOMATO) as m:
        join = _use_fakes(m, _FakeStage())

        def boom(*a, **k):
            raise AssertionError("토마토 사진이 알로카시아 탐지 경로로 갔다")

        m.detect_boxes = boom
        with _roboflow(lambda url, kw: _v4_answer(2)) as (calls, _):
            plant = asyncio.run(m.add_plant(name="방울이", file=_Upload(_photo()), pos="B2", crop="tomato"))
        assert len(calls) == 1 and calls[0][0].endswith("tomato_top_nonboard/4")
        assert [x.calls for x in join.local.models] == [0, 0] and join.stage.calls == 0
        assert plant["crop"] == "tomato" and plant["truss_count_visible"] == 2      # 문턱 아래 1개와 잎은 안 센다
        assert plant["truss_source"] == "roboflow_v4" and plant["truss_note"] == "v4 (Roboflow, 미채점)"
        assert plant["truss_scope"] == "사진 전체 (포기 구분 없음)"
        assert plant["truss_count_label"] == "보이는 꽃 화방 (꽃·봉오리)"
        assert plant["truss_first_seen"] == plant["analysed_at"][:10]
        assert plant["v4_class_counts"] == {"truss": 3, "leaf": 1}                  # 응답에는 남아 있다
        assert plant["size_class"] == "해당 없음" and plant["shoot_count"] is None
        assert plant["leaf_count"] is None and plant["leaf_count_source"] == "not_measured"   # C40 Q5: 측정 안 함
        assert plant["thumb"].startswith("data:image/jpeg;base64,")
        assert plant["growth_log"][-1]["truss_count_visible"] == 2
        # 물주기: 간격을 넣기 전에는 예정일이 없다
        m.water_plant(plant["id"], day=None)
        assert m.PLANTS[plant["id"]]["next_water"] is None and m.PLANTS[plant["id"]]["soil_dry"] is False
        import homefarm_ext
        from fastapi import HTTPException
        try:                                                          # C40 Q5: 토마토 잎 수는 직접 넣지 않는다
            homefarm_ext.manual_entry(plant["id"], leaf_count=14)
            raise AssertionError("토마토 잎 수 직접 입력이 받아들여졌다")
        except HTTPException as e:
            assert e.status_code == 400 and "측정 안 함" in e.detail
        try:                                                          # 단계별 잎 수로 돌아가는 길도 막는다
            asyncio.run(m.update_plant(plant["id"], mature_count=5))
            raise AssertionError("토마토 단계별 잎 수가 받아들여졌다")
        except HTTPException as e:
            assert e.status_code == 400
        p = homefarm_ext.manual_entry(plant["id"], stage_note="개화기", water_interval_days=2)
        assert p["leaf_count"] is None and p["manual"] is True and p["stage_manual"] == "개화기"
        assert p["next_water"] is not None and p["interval_days"] == 2
        assert "leaf_count" not in homefarm_ext.engine_info()["tomato_manual"]
        # 예전 기록의 직접 입력값은 지우지 않는다 (이전 직접 입력값) — 새 사진에도 남는다
        m.PLANTS[plant["id"]].update(leaf_count=14, leaf_count_source="manual")
        with _roboflow(lambda url, kw: _v4_answer(0)):
            again = asyncio.run(m.reanalyze(plant["id"], file=_Upload(_photo())))
        assert again["truss_count_visible"] == 0 and again["truss_first_seen"] == plant["truss_first_seen"]
        assert again["leaf_count"] == 14 and again["leaf_count_source"] == "manual"
        assert again["prev_scan"]["truss_count_visible"] == 2
        notes = {n["rule"]: n for n in homefarm_ext.plant_status(plant["id"])["notes"]}
        assert "first_truss_seen" in notes and "new_leaf" not in notes


def test_tomato_without_key_or_with_an_api_error_says_not_connected_and_keeps_working():
    with _app(FARM_ENGINE="phone_analysis") as m:                       # 키 없음
        _use_fakes(m, None)
        with _roboflow(lambda url, kw: _v4_answer(2)) as (calls, _):
            plant = asyncio.run(m.add_plant(name="키 없음", file=_Upload(_photo()), pos="B3", crop="tomato"))
        assert not calls                                                # 호출 자체를 안 한다
        assert plant["truss_count_visible"] is None and plant["truss_connected"] is False
        assert plant["truss_note"] == "화방: 연결 안 됨 — 직접 입력" and plant["engine"] == "manual"
        import homefarm_ext
        p = homefarm_ext.manual_entry(plant["id"], truss_count_visible=3)
        assert p["truss_count_visible"] == 3 and p["truss_source"] == "manual" and p["truss_first_seen"]
        again = asyncio.run(m.reanalyze(plant["id"], file=_Upload(_photo())))
        assert again["truss_count_visible"] == 3                        # 직접 넣은 값은 남는다
        assert homefarm_ext.engine_info()["truss"]["connected"] is False

    with _app(FARM_ENGINE="phone_analysis", ROBOFLOW_API_KEY=KEY_TOMATO) as m:      # API 오류
        _use_fakes(m, None)

        def broken(url, kw):
            raise ConnectionError(f"proxy said no for {kw['params']['api_key']}")

        out = io.StringIO()
        with _roboflow(broken), contextlib.redirect_stdout(out):
            plant = asyncio.run(m.add_plant(name="오류", file=_Upload(_photo()), pos="B4", crop="tomato"))
        assert plant["truss_connected"] is False and plant["truss_count_visible"] is None
        assert KEY_TOMATO not in json.dumps(plant, ensure_ascii=False) and KEY_TOMATO not in out.getvalue()


class _Resp403:
    status_code, ok, text = 403, False, "Forbidden"

    def json(self):
        return {}


def test_http_403_from_roboflow_is_a_fallback_not_a_crash():
    with _app(FARM_ENGINE="phone_analysis", ROBOFLOW_API_KEY=KEY_TOMATO) as m:
        _use_fakes(m, None)
        import requests
        real = requests.post
        requests.post = lambda url, **kw: _Resp403()
        try:
            plant = asyncio.run(m.add_plant(name="막힘", file=_Upload(_photo()), pos="B5", crop="tomato"))
        finally:
            requests.post = real
        assert plant["truss_connected"] is False and "403" in plant["truss_reason"]


# ── 키가 남지 않는다 ─────────────────────────────────────────────────────
def test_keys_are_in_no_saved_file_and_no_printed_line():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:    # sqlite 가 farm.db 를 잠깐 더 쥐고 있을 수 있다
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with _app(FARM_ENGINE="phone_analysis", ROBOFLOW_API_KEY=KEY_TOMATO, ROBOFLOW_API_KEY_ALOCASIA=KEY_ALOCASIA,
                      FARM_DB=os.path.join(d, "farm.db"), PHOTO_DIR=os.path.join(d, "photos"), FARM_SNAPSHOT_DIR=d) as m:
                import providers.phone_analysis as pa
                assert pa.ENGINE_INFO["stage"].stage is not None           # 키가 있으니 단계 탐지기가 만들어졌다
                assert pa.ENGINE_INFO["stage"].stage.api_key == KEY_ALOCASIA   # 알로카시아 작업 공간의 키
                _use_fakes(m, _FakeStage())
                a = asyncio.run(m.add_plant(name="알로", file=_Upload(_photo()), pos="A1"))
                with _roboflow(lambda url, kw: _v4_answer(1)) as (calls, _):
                    t = asyncio.run(m.add_plant(name="토마", file=_Upload(_photo()), pos="A2", crop="tomato"))
                assert calls[0][1]["params"]["api_key"] == KEY_TOMATO       # 토마토 작업 공간의 키
                m.water_plant(a["id"], day=None)
                backup = json.dumps(m.backup_payload(), ensure_ascii=False)
                m.restore_payload(json.loads(backup))
                import homefarm_ext
                engine = json.dumps(homefarm_ext.engine_info(), ensure_ascii=False, default=str)
                assert t["v4_raw"] and os.path.isfile(os.path.join(d, "photos", *t["v4_raw"].split("/")))
        written = [os.path.join(r, f) for r, _, fs in os.walk(d) for f in fs]
        assert len(written) >= 4, written                 # farm.db, 사진 둘, v4 응답, 복원 직전 스냅숏
        for path in written:
            data = open(path, "rb").read()
            assert KEY_TOMATO.encode() not in data and KEY_ALOCASIA.encode() not in data, path
        for text in (out.getvalue(), backup, engine):
            assert KEY_TOMATO not in text and KEY_ALOCASIA not in text
            assert not re.search(re.escape(KEY_TOMATO[:5]), text) and not re.search(re.escape(KEY_ALOCASIA[:5]), text)


# ── 작물 기본값, 예전 백업 ───────────────────────────────────────────────
OLD_BACKUP = {"kind": "alocasia-farm-backup", "version": 1, "at": "2026-11-24 22:00:00",
              "state": {"plants": {"ab12cd34": {"id": "ab12cd34", "name": "예전 포기", "pos": "C3", "x": -15.0, "z": 0.0,
                                                "rot": 0, "updated": "2026-11-24 21:00:00", "top_leaf_size": "중엽",
                                                "top_leaf_pct": 9.1, "size_class": "중품", "leaf_max_cm": None,
                                                "canopy_cm": None, "leaf_count": 5, "shoot_count": 1, "mature_count": 3,
                                                "old_count": 1, "overlap_count": 0, "overlap_density": 0,
                                                "water_log": ["2026-11-20"], "last_watered": "2026-11-20"}},
                        "pots": [], "leaves": {}, "leaf_fixes": [], "env": {}, "scans": [], "calib": {}}}


def test_a_backup_made_before_this_change_restores_unchanged():
    # 복원 직전 스냅숏이 앱 폴더에 떨어지지 않게 임시 폴더를 잡는다
    with tempfile.TemporaryDirectory() as snap, _app(FARM_ENGINE="phone_analysis", FARM_SNAPSHOT_DIR=snap) as m:
        import homefarm_ext
        before = json.loads(json.dumps(OLD_BACKUP["state"]["plants"]["ab12cd34"]))
        out = m.restore_payload(json.loads(json.dumps(OLD_BACKUP)))
        assert out["counts"]["plants"] == 1
        assert m.PLANTS["ab12cd34"] == before                 # 한 글자도 바뀌지 않는다 (crop 칸도 안 생긴다)
        assert homefarm_ext.crop_of(m.PLANTS["ab12cd34"]) == "alocasia"
        notes = homefarm_ext.plant_status("ab12cd34")["notes"]
        assert all(n["rule"] in ("water_due", "not_photographed") for n in notes), notes
        assert m.PLANTS["ab12cd34"]["next_water"] is not None   # 알로카시아 물주기 계산은 그대로
        again = json.loads(json.dumps(m.backup_payload()))
        assert again["state"]["plants"]["ab12cd34"]["leaf_count"] == 5


def test_crop_defaults_to_alocasia_and_unknown_values_too():
    import homefarm_ext
    assert homefarm_ext.crop_of({}) == "alocasia" and homefarm_ext.crop_of(None) == "alocasia"
    assert homefarm_ext.crop_of("lettuce") == "alocasia" and homefarm_ext.crop_of({"crop": "tomato"}) == "tomato"
    with _app(FARM_ENGINE="phone_analysis") as m:
        _use_fakes(m, None)
        plant = asyncio.run(m.add_plant(name="기본", file=_Upload(_photo()), pos="A1"))    # crop 을 안 보냄
        assert plant["crop"] == "alocasia" and plant["growth_log"][-1]["engine"] == "phone_analysis"


def test_a_model_change_is_marked_in_the_history():
    import homefarm_ext
    plant = {"engine": "phone_analysis", "model_version": "v2+v1", "model_name": "a+b", "stage_source": "none"}
    log = [{"on": "2026-11-24", "leaf_count": 5, "engine": "phone_analysis", "model_version": "v1+v1"},
           {"on": "2026-11-25", "leaf_count": 6}]
    homefarm_ext.extend_growth_row(plant, log)
    assert log[-1]["model_version"] == "v2+v1" and log[-1]["model_changed"] is True
    same = [dict(log[0]), {"on": "2026-11-25", "leaf_count": 6}]
    homefarm_ext.extend_growth_row({**plant, "model_version": "v1+v1"}, same)
    assert "model_changed" not in same[-1]
    old = [{"on": "2026-11-25", "leaf_count": 6}]
    homefarm_ext.extend_growth_row({"leaf_count": 6}, old)       # 예전 방식의 포기에는 아무것도 안 붙는다
    assert old == [{"on": "2026-11-25", "leaf_count": 6}]


# ── EXIF 회전 ────────────────────────────────────────────────────────────
def test_a_photo_with_rotated_exif_is_analysed_upright():
    raw = _photo(size=(640, 480), exif_orientation=6)            # 저장은 가로, 실제로는 세로 사진
    with _app(FARM_ENGINE="phone_analysis", ROBOFLOW_API_KEY=KEY_TOMATO) as m:
        _use_fakes(m, None)
        metrics = m._analyze_file(raw)
        thumb = Image.open(io.BytesIO(base64.b64decode(metrics["thumb"].split(",", 1)[1])))
        assert thumb.height > thumb.width, thumb.size
        with _roboflow(lambda url, kw: {"predictions": [], "image": {"width": 480, "height": 640}}) as (calls, _):
            import homefarm_ext
            t = homefarm_ext.analyze_tomato(raw)
        sent = Image.open(io.BytesIO(base64.b64decode(calls[0][1]["data"])))
        assert sent.size == (480, 640)                           # 세워서 보낸다 — 상자와 화면 방향이 맞게
        tt = Image.open(io.BytesIO(base64.b64decode(t["thumb"].split(",", 1)[1])))
        assert tt.height > tt.width
    plain = _photo()
    with _app(FARM_ENGINE="phone_analysis", ROBOFLOW_API_KEY=KEY_TOMATO) as m:
        with _roboflow(lambda url, kw: _v4_answer(0)) as (calls, _):
            import homefarm_ext
            homefarm_ext.analyze_tomato(plain)
        assert base64.b64decode(calls[0][1]["data"]) == plain     # 회전 정보가 없으면 받은 파일 그대로


# ── 실행 스크립트 ────────────────────────────────────────────────────────
def test_demo_start_scripts_hold_no_key_and_use_the_same_records_and_port():
    for name in ("start_homefarm_demo.bat", "start_homefarm_demo.sh"):
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            text = f.read()
        code = "\n".join(l for l in text.splitlines() if not l.lstrip().lower().startswith(("rem", "#")))
        assert not re.search(r"ROBOFLOW_API_KEY(_ALOCASIA)?=[A-Za-z0-9]", code), name     # 키 값이 적혀 있지 않다
        assert "farm_env" not in code and "api.txt" not in text, name
        assert re.search(r"FARM_ENGINE=phone_analysis", code), name
        assert set(re.findall(r"PORT[=:\-\"{]*\s*(\d{4,5})", code)) == {"8456"}, name
        for key in ("FARM_DB", "PHOTO_DIR", "FARM_SNAPSHOT_DIR"):
            assert re.search(rf"\b{key}=.*APP_DATA", code), (name, key)
        assert "%ROBOFLOW_API_KEY" not in code and "$ROBOFLOW_API_KEY\"" not in code, name   # 키를 화면에 찍지 않는다
    with open(os.path.join(HERE, "start_homefarm.bat"), encoding="utf-8") as f:
        assert "FARM_ENGINE" not in f.read()                     # 키 없는 실행 스크립트는 그대로다


# ── 잎 마스크 → 잎 자기 편차 (C40 Part C) ─────────────────────────────────
class _FakeMasker:
    """SAM 흉내: 상자 안에 꼭 맞는 타원 마스크. torch 없이 돈다."""
    weights_sha256 = "f" * 64

    def __init__(self, fail=None, grow=0):
        self.fail, self.grow, self.calls = fail, grow, 0

    def masks(self, rgb, boxes):
        import numpy as np
        self.calls += 1
        if self.fail:
            raise self.fail
        h, w = rgb.shape[:2]
        yy, xx = np.mgrid[:h, :w]
        out = []
        for x1, y1, x2, y2 in boxes:
            cx, cy, rx, ry = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2 + self.grow, (y2 - y1) / 2
            out.append((((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 <= 1, 0.95))
        return out


def test_leaf_masks_give_per_leaf_and_per_plant_deviation_with_an_overlay():
    with tempfile.TemporaryDirectory() as tmp, _app(FARM_ENGINE="phone_analysis", PHOTO_DIR=tmp) as m:
        import homefarm_ext
        import providers.leaf_mask as lm
        import status
        _use_fakes(m, _FakeStage())
        masker = _FakeMasker()
        lm.set_masker(masker)
        plant = asyncio.run(m.add_plant(name="편차", file=_Upload(_photo()), pos="C3"))
        d = plant["leaf_deviation"]
        assert masker.calls == 1 and plant["leaf_count"] == 3 and plant["leaf_deviation_reason"] == ""
        assert d["mask_source"] == "sam2.1_base_plus · 제안" and len(d["params_sha256"]) == 64 and d["version"] == "v2.1"
        assert d["leaves_counted"] == d["leaves_measured"] == 3 and [l["n"] for l in d["leaves"]] == [1, 2, 3]
        for leaf in d["leaves"]:
            assert leaf["measured"] and leaf["mask_px"] > 0 and leaf["overlap_moved_px"] == 0
            for k in ("abnormal_pct", "yellow_edge_pct", "yellow_centre_pct", "tip_brown_pct", "shade_pct"):
                assert isinstance(leaf[k], (int, float)), k
        assert d["abnormal_pct"] < 5                          # 고른 초록 타원
        assert set(d["seconds"]) == {"mask", "measure", "overlay", "total"}
        # 겹쳐 보기 그림: 사진 폴더에 남고 기록이 그 경로를 가리킨다
        with Image.open(os.path.join(tmp, d["overlay"])) as pic:
            assert pic.format == "JPEG" and pic.height > 480 * pic.width / 640   # 아래에 범례 띠
        # 상태 알림: 값만 (기준값 없음, info)
        rules = {n["rule"]: n for n in status.notes(m.PLANTS[plant["id"]])}
        for r in ("edge_yellowing", "tip_browning"):
            assert rules[r]["level"] == "info" and rules[r]["threshold"] is None and "제안 마스크" in rules[r]["text"]
        assert "deviation_change" not in rules                 # 직전 기록이 없다
        # 다시 찍으면 직전 기록과 견준다 (같은 마스크 출처·같은 sha)
        again = asyncio.run(m.reanalyze(plant["id"], file=_Upload(_photo())))
        assert again["prev_scan"]["leaf_deviation"]["abnormal_pct"] == d["abnormal_pct"]
        assert again["growth_log"][-1]["leaf_deviation"]["mask_source"] == "sam2.1_base_plus · 제안"
        rules = {n["rule"]: n for n in status.notes(m.PLANTS[plant["id"]])}
        assert rules["deviation_change"]["threshold"] is None
        info = homefarm_ext.engine_info()["leaf_mask"]
        assert info["connected"] and info["last_leaves"] == 3 and info["last_seconds"]["total"] >= 0
        assert any(k["key"] == "FARM_LEAF_MASK" for k in homefarm_ext.engine_info()["settings"]["knobs"])


def test_overlapping_leaf_masks_go_to_the_higher_confidence_leaf():
    with _app(FARM_ENGINE="phone_analysis") as m:
        import providers.leaf_mask as lm
        join = _use_fakes(m, None)
        join.local.models[1].boxes = [_box("leaf", 80, 90, 220, 190, conf=0.6), _box("leaf", 190, 90, 330, 190, conf=0.9)]
        lm.set_masker(_FakeMasker())
        d = m._analyze_file(_photo())["leaf_deviation"]
        moved = [l["overlap_moved_px"] for l in d["leaves"]]
        assert moved[0] > 0 and moved[1] == 0 and d["overlap"]["moved_px"] == moved[0]


def test_a_leaf_cut_off_by_the_photo_border_is_counted_but_not_measured():
    with _app(FARM_ENGINE="phone_analysis") as m:
        import providers.leaf_mask as lm
        join = _use_fakes(m, None)
        join.local.models[1].boxes = [_box("leaf", 80, 90, 220, 190), _box("leaf", 0, 300, 120, 420)]
        lm.set_masker(_FakeMasker())
        metrics = m._analyze_file(_photo())
        d = metrics["leaf_deviation"]
        assert metrics["leaf_count"] == 2 and d["leaves_counted"] == 2 and d["leaves_measured"] == 1
        edge = d["leaves"][1]
        assert edge["measured"] is False and "가장자리" in edge["reason"] and "abnormal_pct" not in edge
        assert d["measured_px"] < d["leaves"][0]["mask_px"] + 1


def test_mask_failure_keeps_the_scan_and_records_why_and_drops_old_values():
    with _app(FARM_ENGINE="phone_analysis") as m:
        import providers.leaf_mask as lm
        _use_fakes(m, _FakeStage())
        lm.set_masker(_FakeMasker())
        plant = asyncio.run(m.add_plant(name="실패", file=_Upload(_photo()), pos="C4"))
        assert plant["leaf_deviation"]
        lm.set_masker(_FakeMasker(fail=MemoryError("out of memory")))
        again = asyncio.run(m.reanalyze(plant["id"], file=_Upload(_photo())))
        assert again["leaf_count"] == 3 and again["leaf_deviation"] is None
        assert "MemoryError" in again["leaf_deviation_reason"]
        import status
        rules = {n["rule"] for n in status.notes(m.PLANTS[plant["id"]])}
        assert not rules & {"edge_yellowing", "tip_browning", "deviation_change"}     # 옛 값을 보이지 않는다


def test_leaf_mask_is_off_by_default_and_a_missing_model_is_a_reason_not_a_crash():
    with _app(FARM_ENGINE="phone_analysis") as m:
        _use_fakes(m, _FakeStage())
        metrics = m._analyze_file(_photo())
        assert metrics["leaf_count"] == 3 and metrics["leaf_deviation"] is None
        assert "FARM_LEAF_MASK=off" in metrics["leaf_deviation_reason"]
    with _app(FARM_ENGINE="phone_analysis", FARM_LEAF_MASK="sam") as m:
        import providers.leaf_mask as lm
        _use_fakes(m, _FakeStage())
        real = lm.SamLeafMasker

        class _Missing:
            def __init__(self):
                raise FileNotFoundError("SAM checkpoint not found")
        lm.SamLeafMasker = _Missing                              # 가중치가 없는 PC
        try:
            metrics = m._analyze_file(_photo())
            again = m._analyze_file(_photo())                    # 실패한 불러오기를 매번 다시 하지 않는다
        finally:
            lm.SamLeafMasker = real
        assert again["leaf_deviation"] is None and again["leaf_deviation_reason"] == metrics["leaf_deviation_reason"]
        assert metrics["leaf_count"] == 3 and metrics["leaf_deviation"] is None and metrics["leaf_deviation_reason"]
        assert lm.STATE["connected"] is False and lm.STATE["reason"]


def test_without_farm_engine_no_leaf_deviation_field_is_added():
    with _app() as m:
        import providers.leaf_mask as lm
        lm.set_masker(_FakeMasker())
        plant = asyncio.run(m.add_plant(name="예전", file=_Upload(_photo()), pos="C5"))
        assert "leaf_deviation" not in plant and "leaf_deviation_reason" not in plant


# ── 잎 쏠림(c) · 파이프라인 기울기(a) (C40 Part D) ─────────────────────────
def _owner_photo(org, raw, analyze):
    """소유자 선이 있는 사진 목록과 organ_pipeline.analyze 를 가짜로 바꾼다 (실제 자료·모델을 읽지 않는다)."""
    import hashlib
    org._INDEX.clear()
    if raw is not None:
        org._INDEX[hashlib.sha256(raw).hexdigest()] = {"photo_id": "ph9999", "path": "fake.jpg"}
    org.STATE["owner_photos_indexed"] = len(org._INDEX)
    org._ANALYZE = analyze


def _fake_pipeline(path, photo_id=None):
    lean = {"angle_from_vertical_deg": {"0": 5.0, "0.5": 18.0, "1": 40.0}, "sag": {"px": 12.0}, "curvature": {"total_turning_deg": 35.0}}
    return {"tool": "phone_analysis.organ_pipeline 1.0",
            "plants": [{"plant_id": "p01", "box_xyxy": [58.0, 42.0, 582.0, 438.0]}, {"plant_id": "p02", "box_xyxy": [600, 0, 640, 40]}],
            "petioles": [{"organ_id": "c01:a1", "organ": "petiole", "plant_id": "p01", "status": "visible_evidence",
                          "provenance": "human (owner G1 line)", "lean": lean},
                         {"organ_id": "c02:a1", "organ": "petiole", "plant_id": "p02", "status": "visible_evidence",
                          "provenance": "human (owner G1 line)", "lean": lean}]}


def test_leaf_offset_comes_from_the_leaf_masks_and_the_canopy_box_bottom():
    with _app(FARM_ENGINE="phone_analysis", FARM_ORGAN="on") as m:
        import math
        import providers.leaf_mask as lm
        import providers.organ as org
        import status
        _use_fakes(m, _FakeStage())
        lm.set_masker(_FakeMasker())
        _owner_photo(org, None, None)
        plant = asyncio.run(m.add_plant(name="쏠림", file=_Upload(_photo()), pos="D1"))
        o = plant["leaf_offset"]
        assert o["status"] == "inferred" and o["label"] == "잎 쏠림" and o["line_source"] == "none"
        assert o["base_xy"] == [320.0, 440.0] and o["base_status"] == "inferred" and o["leaves_used"] == 3
        left, mid, right = o["leaves"]
        assert left["leaf_offset_angle_deg"] < 0 < right["leaf_offset_angle_deg"]      # + = 화면 오른쪽
        cx, cy = o["centroid_xy"]
        assert o["leaf_offset_angle_deg"] == round(math.degrees(math.atan2(cx - 320, -(cy - 440))), 1)
        assert len(o["params_sha256"]) == 64 and "_canopy_px" not in plant
        assert plant["pipeline_lean"] is None and "소유자 잎자루 선 없음" in plant["pipeline_lean_reason"]
        rules = {n["rule"]: n for n in status.notes(m.PLANTS[plant["id"]])}
        assert "잎 쏠림" in rules["leaf_offset_value"]["text"] and "lean_value" not in rules


def test_pipeline_lean_only_for_an_owner_line_photo_and_only_for_this_plant():
    raw = _photo()
    with _app(FARM_ENGINE="phone_analysis", FARM_ORGAN="on") as m:
        import providers.organ as org
        import status
        _use_fakes(m, _FakeStage())
        _owner_photo(org, raw, _fake_pipeline)
        plant = asyncio.run(m.add_plant(name="선", file=_Upload(raw), pos="D2"))
        lean = plant["pipeline_lean"]
        assert lean["status"] == "visible_evidence" and lean["line_source"] == "owner" and lean["photo_id"] == "ph9999"
        assert lean["pipeline_plant_id"] == "p01" and [p["organ_id"] for p in lean["petioles"]] == ["c01:a1"]
        assert lean["petioles"][0]["lean"]["angle_from_vertical_deg"]["1"] == 40.0
        # 마스크가 꺼져 있으면 잎 쏠림은 값 없이 unresolved + 이유 (오류 아님) — 두 값은 따로다
        assert plant["leaf_offset"]["status"] == "unresolved" and plant["leaf_offset"]["reason_code"] == "no_leaf_masks"
        assert "FARM_LEAF_MASK" in plant["leaf_offset_reason"] and "leaf_offset_angle_deg" not in plant["leaf_offset"]
        rules = {n["rule"]: n for n in status.notes(m.PLANTS[plant["id"]])}
        assert "c01:a1: 밑 5° · 가운데 18° · 끝 40°" in rules["lean_value"]["text"]
        assert rules["leaf_offset_value"]["text"].startswith("잎 쏠림: 값 없음 — 잎 마스크가")


def test_no_canopy_box_leaves_the_leaf_offset_unresolved_with_a_reason_code():
    with _app(FARM_ENGINE="phone_analysis", FARM_ORGAN="on") as m:
        import providers.leaf_mask as lm
        import providers.organ as org
        import status
        join = _use_fakes(m, None)
        join.local.models[0].boxes = []                          # close-up photo: no canopy box
        lm.set_masker(_FakeMasker())
        _owner_photo(org, None, None)
        plant = asyncio.run(m.add_plant(name="근접", file=_Upload(_photo()), pos="D4"))
        o = plant["leaf_offset"]
        assert o["status"] == "unresolved" and o["reason_code"] == "no_canopy_box" and "leaf_offset_angle_deg" not in o
        assert plant["leaf_count"] == 3 and plant["leaf_deviation"]               # the other values are unchanged
        n = {x["rule"]: x for x in status.notes(m.PLANTS[plant["id"]])}["leaf_offset_value"]
        assert n["text"].startswith("잎 쏠림: 값 없음 — 포기 상자를 찾지 못했습니다")


def test_organ_failures_keep_the_scan():
    raw = _photo()
    with _app(FARM_ENGINE="phone_analysis", FARM_ORGAN="on") as m:
        import providers.organ as org
        _use_fakes(m, _FakeStage())

        def broken(path, photo_id=None):
            raise MemoryError("depth model")
        _owner_photo(org, raw, broken)
        metrics = homefarm_ext_analyze(m, raw)
        assert metrics["leaf_count"] == 3 and metrics["pipeline_lean"] is None and "MemoryError" in metrics["pipeline_lean_reason"]
        assert org.STATE["reason"]


def homefarm_ext_analyze(m, raw):
    import homefarm_ext
    return homefarm_ext.analyze(raw, None, m._analyze_file)


def test_organ_values_are_off_by_default_and_absent_without_farm_engine():
    with _app(FARM_ENGINE="phone_analysis") as m:
        _use_fakes(m, _FakeStage())
        metrics = homefarm_ext_analyze(m, _photo())
        assert metrics["leaf_offset"] is None and metrics["pipeline_lean"] is None
        assert "FARM_ORGAN=off" in metrics["leaf_offset_reason"] and "FARM_ORGAN=off" in metrics["pipeline_lean_reason"]
    with _app(FARM_ORGAN="on") as m:
        plant = asyncio.run(m.add_plant(name="예전", file=_Upload(_photo()), pos="D3"))
        assert not {"leaf_offset", "pipeline_lean", "leaf_offset_reason", "pipeline_lean_reason", "_canopy_px"} & set(plant)


def test_depth_loads_without_the_sam_folders_on_the_path_and_the_path_comes_back():
    """Import order (shortcut in providers/organ.py): no weights are loaded — the depth backend is a fake."""
    import types
    import providers.organ as org
    org._repo()
    from phone_analysis import common, organ_pipeline
    from phone_analysis.providers import depth as backends
    sam = common.load(common.REPO_ROOT / "config" / "config.json")["providers"]["sam"]
    runtime = os.path.abspath(str(common.repo_path(sam["runtime"])))
    fake_tqdm = types.ModuleType("tqdm")
    fake_tqdm.__file__ = os.path.join(runtime, "tqdm", "__init__.py")        # as if sam2 had imported it from there
    saved_mod, saved_path = sys.modules.get("tqdm"), list(sys.path)
    saved_make, saved_depth = backends.make, organ_pipeline._CACHE.pop("depth", None)
    seen = {}

    def fake_make(model, threads):
        seen["sam_dir_on_path"] = any(os.path.normcase(os.path.abspath(x or ".")) == os.path.normcase(runtime) for x in sys.path)
        seen["runtime_tqdm_cached"] = getattr(sys.modules.get("tqdm"), "__file__", "") == fake_tqdm.__file__
        return "fake depth backend"

    sys.modules["tqdm"] = fake_tqdm
    sys.path.insert(0, runtime)
    backends.make = fake_make
    try:
        analyze = org._load_pipeline()
        assert analyze is organ_pipeline.analyze and organ_pipeline._CACHE["depth"] == "fake depth backend"
        assert seen == {"sam_dir_on_path": False, "runtime_tqdm_cached": False}
        assert sys.path[0] == runtime                                           # put back afterwards
    finally:
        backends.make = saved_make
        organ_pipeline._CACHE.pop("depth", None)
        if saved_depth is not None:
            organ_pipeline._CACHE["depth"] = saved_depth
        sys.path[:] = saved_path
        if saved_mod is not None:
            sys.modules["tqdm"] = saved_mod
        else:
            sys.modules.pop("tqdm", None)
        org.reset()


def test_leaf_masks_run_the_image_encoder_once_per_photo():
    """T1 (2026-12-03): set_image (the heavy encoder) once per photo, the light decoder once per box."""
    import numpy as np
    from providers.leaf_mask import SamLeafMasker

    class _Predictor:
        def __init__(self):
            self.encoder_calls, self.decoder_calls = 0, 0

        def set_image(self, rgb):
            self.encoder_calls += 1

        def predict(self, box, multimask_output):
            self.decoder_calls += 1
            m = np.zeros((1, 20, 30), bool)
            x1, y1, x2, y2 = (int(v) for v in box)
            m[0, y1:y2, x1:x2] = True
            return m, np.array([0.9]), None

    masker = SamLeafMasker.__new__(SamLeafMasker)               # no weights loaded
    masker.predictor = _Predictor()
    out = masker.masks(np.zeros((20, 30, 3), np.uint8), [[1, 1, 5, 5], [10, 2, 20, 8], [3, 10, 9, 18]])
    assert masker.predictor.encoder_calls == 1 and masker.predictor.decoder_calls == 3
    assert [int(m.sum()) for m, _ in out] == [16, 60, 48]


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ✔ {t.__name__}")
    print(f"\n{len(tests)}개 통과")
