"""POST /api/v1/measure (docs/app_api.md §7) — fakes only: no Supabase, no network, no model weights run.

Run:  python test_measure.py
"""

import contextlib
import os
import tempfile

from fastapi.testclient import TestClient

from test_homefarm_demo import _app, _photo, _use_fakes

SUPA = {"SUPABASE_URL": "https://example.supabase.co", "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test"}
OWN_ENV = ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "FARM_ALLOWED_ORIGINS", "FARM_RAW_EXTRACT")
USER = "11111111-2222-3333-4444-555555555555"
GOOD = {"Authorization": "Bearer good-token"}
BODY = {"photo_path": f"{USER}/plant/a.jpg", "plant_id": "p-1", "crop": "alocasia"}
MEASURED = {"leaf_count", "size_class", "canopy_cm", "leaf_max_cm",
            "colour_box_rgb", "colour_box_leaves", "colour_box_of", "colour_box_via"}


class _Resp:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body or {}

    def json(self):
        return self._body


def _login(url, headers=None, timeout=None):
    return _Resp(200, {"id": USER}) if headers["Authorization"] == "Bearer good-token" else _Resp(401)


@contextlib.contextmanager
def _measure_app(env=None, fakes=True, photo=None, **app_env):
    """App with fake login + fake Storage. Yields (client, main module, fetch calls)."""
    import measure
    saved = {k: os.environ.get(k) for k in OWN_ENV}
    saved_fetch, saved_get = measure.FETCH, measure.HTTP_GET
    os.environ.update(SUPA if env is None else env)
    calls = []
    measure.HTTP_GET = _login
    measure.FETCH = lambda settings, path, token: calls.append((path, token)) or (photo if photo is not None else _photo())
    try:
        with _app(**app_env) as m:
            if fakes:
                _use_fakes(m)
            yield TestClient(m.app), m, calls
    finally:
        measure.FETCH, measure.HTTP_GET = saved_fetch, saved_get
        for k, v in saved.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def test_returns_exactly_the_p1_values():
    with _measure_app(FARM_ENGINE="phone_analysis") as (client, m, calls):
        r = client.post("/api/v1/measure", json=BODY, headers=GOOD)
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["schema"] == "homefarm-c-plant-measure-1" and out["plant_id"] == "p-1"
        assert set(out["measured"]) == MEASURED
        assert out["measured"]["leaf_count"] == 3
        assert out["photo_size"] == {"w": 640, "h": 480}
        assert out["engine"]["name"] == "phone_analysis"
        assert out["engine"]["model_name"] == "canopy_detector_v14+leaf_box_detector_v14"
        assert out["engine"]["canopy"] == "canopy_detector_v14 v1"            # fakes carry no registry sha
        assert any("CAM_HEIGHT_CM" in x for x in out["limits"]) and len(out["limits"]) == 4
        assert calls == [(BODY["photo_path"], "good-token")]
        assert "thumb" not in out and "shoot_count" not in str(out)


def test_login_is_required():
    with _measure_app(FARM_ENGINE="phone_analysis") as (client, m, calls):
        assert client.post("/api/v1/measure", json=BODY).status_code == 401
        assert client.post("/api/v1/measure", json=BODY, headers={"Authorization": "Bearer bad"}).status_code == 401
        assert calls == []


def test_only_own_photos():
    with _measure_app(FARM_ENGINE="phone_analysis") as (client, m, calls):
        for path in ("someone-else/a.jpg", f"{USER}/../x/a.jpg"):
            r = client.post("/api/v1/measure", json={**BODY, "photo_path": path}, headers=GOOD)
            assert r.status_code == 403, path
        assert calls == []


def test_photo_errors():
    with _measure_app(FARM_ENGINE="phone_analysis", photo=b"not a photo") as (client, m, calls):
        assert client.post("/api/v1/measure", json=BODY, headers=GOOD).status_code == 422
    from phone_analysis.measure import service   # the limit lives in the shared contract since R1 WP1
    saved = service.MAX_PIXELS
    service.MAX_PIXELS = 100
    try:
        with _measure_app(FARM_ENGINE="phone_analysis") as (client, m, calls):
            assert client.post("/api/v1/measure", json=BODY, headers=GOOD).status_code == 413
    finally:
        service.MAX_PIXELS = saved


def test_not_v14_engine_answers_503():
    with _measure_app(fakes=False) as (client, m, calls):          # legacy engine (no FARM_ENGINE)
        r = client.post("/api/v1/measure", json=BODY, headers=GOOD)
        assert r.status_code == 503 and "분석 모델" in r.json()["detail"]
        assert calls == []


def test_missing_supabase_settings_answers_503_and_engine_says_why():
    with _measure_app(env={}, FARM_ENGINE="phone_analysis") as (client, m, calls):
        assert client.post("/api/v1/measure", json=BODY, headers=GOOD).status_code == 503
        info = client.get("/api/engine").json()["measure"]
        assert info["ready"] is False and "SUPABASE_URL" in info["reason"]
    with _measure_app(FARM_ENGINE="phone_analysis") as (client, m, calls):
        assert client.get("/api/engine").json()["measure"] == {"ready": True, "reason": ""}


def test_nothing_is_saved_and_raw_extract_is_not_run():
    from providers import raw_extract
    submitted = []
    saved_submit = raw_extract.submit
    raw_extract.submit = lambda raw: submitted.append(raw) or {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:   # sqlite may keep the file open on Windows
        db = os.path.join(tmp, "farm.db")
        try:
            env = {**SUPA, "FARM_RAW_EXTRACT": "on"}
            with _measure_app(env=env, FARM_ENGINE="phone_analysis", FARM_DB=db) as (client, m, calls):
                m.PLANTS["p0"] = {"id": "p0", "name": "기존"}
                m.save_state()
                before = open(db, "rb").read()
                plants = {k: dict(v) for k, v in m.PLANTS.items()}
                assert client.post("/api/v1/measure", json=BODY, headers=GOOD).status_code == 200
                after = open(db, "rb").read()
                assert before == after and {k: dict(v) for k, v in m.PLANTS.items()} == plants
        finally:
            raw_extract.submit = saved_submit
    assert submitted == []


def test_cors_allows_only_listed_origins():
    with _measure_app(FARM_ENGINE="phone_analysis") as (client, m, calls):
        pre = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
        ok = client.options("/api/v1/measure", headers={"Origin": "http://localhost:3000", **pre})
        assert ok.status_code == 200 and ok.headers["access-control-allow-origin"] == "http://localhost:3000"
        bad = client.options("/api/v1/measure", headers={"Origin": "http://evil.example", **pre})
        assert bad.status_code == 400 and "access-control-allow-origin" not in bad.headers
        assert client.get("/api/engine").status_code == 200                 # same-origin app pages unchanged


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ✔ {t.__name__}")
    print(f"\n{len(tests)}개 통과")
