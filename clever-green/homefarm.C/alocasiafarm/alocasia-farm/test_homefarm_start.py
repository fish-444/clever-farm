"""homefarm.C 실행 스크립트 스모크 테스트 (네트워크·키 불필요)

실행:  python test_homefarm_start.py

start_homefarm.bat / .sh 로 켰을 때 지켜야 하는 것을 확인한다:
  · 기록(farm.db, photos/, 복원 직전 스냅숏)이 앱 폴더가 아니라 지정한 폴더에 남는다
  · 키 없이 데모 엔진으로 등록 → 스캔 → 물주기 → 재시작 → 백업·복원이 된다
  · 그러는 동안 앱 폴더에는 아무것도 생기지 않는다
실제 app_data/ 는 건드리지 않는다 — 같은 환경변수를 임시 폴더로 잡아서 돈다.
"""

import asyncio
import importlib
import io
import json
import os
import re
import sys
import tempfile
from datetime import date

from PIL import Image, ImageDraw

# 다른 테스트 파일과 같다 — 따로 정하지 않은 테스트는 파일을 남기지 않는다.
# (기록을 실제로 남겨 보는 테스트는 아래에서 임시 폴더를 직접 잡는다)
os.environ["FARM_DB"] = ""
os.environ["PHOTO_DIR"] = ""

HERE = os.path.dirname(os.path.abspath(__file__))
# 다른 실행 스크립트·uvicorn 기본값과 겹치면 안 되는 포트들
TAKEN_PORTS = {"8000", "8123", "8234", "8345"}
# 앱이 스스로 만드는 것 — 키가 빈 설정 파일과 파이썬·pytest 캐시
SELF_MADE = {"farm_env.bat", "farm_env.sh", "__pycache__", ".pytest_cache"}


class _Upload:
    content_type = "image/jpeg"

    def __init__(self, raw):
        self._raw = raw

    async def read(self):
        return self._raw


def _photo() -> bytes:
    """data/ 의 사진을 쓰지 않으려고 그 자리에서 그린다."""
    im = Image.new("RGB", (640, 480), (120, 100, 80))
    d = ImageDraw.Draw(im)
    for x, y in ((150, 140), (330, 220), (470, 330)):
        d.ellipse([x - 70, y - 50, x + 70, y + 50], fill=(40, 130, 60))
    buf = io.BytesIO()
    im.save(buf, format="JPEG")
    return buf.getvalue()


def _script(name: str) -> str:
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def _app_folder() -> set:
    return set(os.listdir(HERE)) - SELF_MADE


# ── 실행 스크립트 ────────────────────────────────────────────────────────
def test_start_scripts_put_every_record_under_app_data():
    for name in ("start_homefarm.bat", "start_homefarm.sh"):
        text = _script(name)
        assert "app_data" in text, name
        for key in ("FARM_DB", "PHOTO_DIR", "FARM_SNAPSHOT_DIR"):
            line = next((l for l in text.splitlines()
                         if re.search(rf"\b{key}=", l) and not l.lstrip().startswith(("rem", "#"))), None)
            assert line and "APP_DATA" in line, (name, key, line)


def test_start_scripts_use_no_key_and_pick_no_engine():
    for name in ("start_homefarm.bat", "start_homefarm.sh"):
        text = _script(name)
        # 키에 값이 적혀 있으면 안 된다 (비우는 줄만 허용)
        assert not re.search(r"ROBOFLOW_API_KEY=[^\s\"]", text), name
        # 엔진을 고르지 않는다 → providers.select() 의 기존 순서대로 데모로 떨어진다
        assert "FARM_ENGINE" not in text, name
        # 키 파일을 부르지도 만들지도 않는다 (빈 farm_env 는 앱이 스스로 만든다)
        assert "farm_env" not in text, name


def test_start_scripts_use_a_port_of_their_own():
    for name in ("start_homefarm.bat", "start_homefarm.sh"):
        ports = set(re.findall(r"PORT[=:\-\"{]*\s*(\d{4,5})", _script(name)))
        assert ports == {"8456"}, (name, ports)
        assert not (ports & TAKEN_PORTS), (name, ports)


def test_the_existing_start_scripts_still_use_their_own_port():
    """start.bat / start.sh 는 손대지 않았다 — 8123 그대로여야 두 앱을 같이 켤 수 있다."""
    assert "set PORT=8123" in _script("start.bat")
    assert "PORT=8123" in _script("start.sh")


# ── 복원 직전 스냅숏의 자리 ──────────────────────────────────────────────
def test_the_restore_snapshot_goes_where_the_setting_says():
    import main
    old = os.environ.get("FARM_SNAPSHOT_DIR")
    before = _app_folder()
    try:
        with tempfile.TemporaryDirectory() as d:
            os.environ["FARM_SNAPSHOT_DIR"] = d
            out = main.restore_payload({"kind": "alocasia-farm-backup", "version": 1,
                                        "state": {"plants": {}}})
            assert out["previous_saved_to"] == os.path.join(d, "farm-backup-이전.json"), out
            assert os.path.isfile(out["previous_saved_to"])
        assert _app_folder() == before, _app_folder() ^ before
    finally:
        if old is None:
            os.environ.pop("FARM_SNAPSHOT_DIR", None)
        else:
            os.environ["FARM_SNAPSHOT_DIR"] = old
        main.PLANTS.clear()


def test_without_the_setting_the_snapshot_stays_in_the_run_folder():
    """기본 동작은 예전 그대로다 — 설정이 없으면 실행 폴더에 남는다."""
    import main
    old = os.environ.pop("FARM_SNAPSHOT_DIR", None)
    cwd = os.getcwd()
    try:
        with tempfile.TemporaryDirectory() as d:
            try:
                os.chdir(d)
                out = main.restore_payload({"kind": "alocasia-farm-backup", "version": 1,
                                            "state": {"plants": {}}})
                assert os.path.dirname(out["previous_saved_to"]) == os.getcwd(), out
            finally:
                os.chdir(cwd)
    finally:
        if old is not None:
            os.environ["FARM_SNAPSHOT_DIR"] = old
        main.PLANTS.clear()


# ── 등록 → 스캔 → 물주기 → 재시작 → 백업·복원 ───────────────────────────
def test_records_live_in_the_data_folder_and_survive_a_restart():
    keys = ("FARM_DB", "PHOTO_DIR", "FARM_SNAPSHOT_DIR", "ROBOFLOW_API_KEY", "FARM_ENGINE")
    saved_env = {k: os.environ.get(k) for k in keys}
    saved_main = sys.modules.get("main")
    before = _app_folder()
    with tempfile.TemporaryDirectory() as d:
        try:
            # 실행 스크립트가 잡는 것과 같은 값. 키는 비우고 엔진은 고르지 않는다.
            os.environ["FARM_DB"] = os.path.join(d, "farm.db")
            os.environ["PHOTO_DIR"] = os.path.join(d, "photos")
            os.environ["FARM_SNAPSHOT_DIR"] = d
            os.environ["ROBOFLOW_API_KEY"] = ""
            os.environ.pop("FARM_ENGINE", None)

            sys.modules.pop("main", None)
            m = importlib.import_module("main")
            assert m.ENGINE_LABEL.split()[0] == "demo", m.ENGINE_LABEL   # "demo + color-post"
            assert not m.PLANTS, "새 기록 폴더는 빈 상태로 시작해야 한다"

            raw = _photo()
            plant = asyncio.run(m.add_plant(name="시험 포기", file=_Upload(raw), pos="C3"))
            pid = plant["id"]
            scan = asyncio.run(m.scan_farm(file=_Upload(raw), replace=None, mode="keep"))
            assert scan["count"] >= 1, scan
            m.water_plant(pid, day=None)
            today = date.today().isoformat()
            assert m.PLANTS[pid]["last_watered"] == today

            # 재시작 — 모듈을 새로 읽어 저장된 것을 불러온다
            sys.modules.pop("main", None)
            m2 = importlib.import_module("main")
            assert pid in m2.PLANTS, list(m2.PLANTS)
            assert m2.PLANTS[pid]["name"] == "시험 포기"
            assert m2.PLANTS[pid]["last_watered"] == today
            assert len(m2.SCANS) == 1, m2.SCANS

            # 기록은 전부 지정한 폴더 안에 있다
            assert os.path.isfile(os.path.join(d, "farm.db"))
            photos = [os.path.join(r, f) for r, _, fs in os.walk(os.path.join(d, "photos")) for f in fs]
            assert len(photos) == 2, photos            # 개체 사진 1 + 전체 사진 1
            assert os.path.isfile(os.path.join(d, "photos", *m2.SCANS[0]["rel"].split("/")))

            # 백업을 내려받아 지우고 되살린다
            backup = json.loads(json.dumps(m2.backup_payload(), ensure_ascii=False))
            n_plants = len(m2.PLANTS)
            m2.PLANTS.clear(); m2.LEAVES.clear(); m2.SCANS.clear()
            m2.save_state()
            out = m2.restore_payload(backup)
            assert out["counts"]["plants"] == n_plants and pid in m2.PLANTS, out
            assert out["previous_saved_to"] == os.path.join(d, "farm-backup-이전.json"), out

            # 되살린 것도 재시작 뒤에 남아 있다
            sys.modules.pop("main", None)
            m3 = importlib.import_module("main")
            assert m3.PLANTS[pid]["last_watered"] == today

            # 앱 폴더에는 아무것도 안 생겼다
            assert _app_folder() == before, _app_folder() ^ before
        finally:
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            # 다른 테스트 파일이 쓰는 전역을 어지르지 않고 나간다
            for mod in {id(x): x for x in (sys.modules.get("main"), saved_main) if x is not None}.values():
                mod.PLANTS.clear(); mod.POTS.clear(); mod.LEAVES.clear()
                mod.LEAF_FIXES.clear(); mod.SCANS.clear()
            if saved_main is not None:
                sys.modules["main"] = saved_main


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ✔ {t.__name__}")
    print(f"\n{len(tests)}개 통과")
