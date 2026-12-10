"""Tests for api/scan_stub.py (the token check is replaced by a fixed user).

Run from homefarm.D:  python -m pytest api/tests -q
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Header, HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from api.scan_stub import FIXTURE_PATH, MSG_FOREIGN_PHOTO, ScanRequest, build_app, fixture_places, stub_answer  # noqa: E402
from api.supabase_auth import AuthSettings  # noqa: E402

USER = "11111111-1111-1111-1111-111111111111"
SETTINGS = AuthSettings(supabase_url="https://example.supabase.co", publishable_key="k",
                        allowed_origins=["http://localhost:3000"])
FIXTURE = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
NOW = datetime(2026, 12, 4, 3, 0, tzinfo=timezone.utc)


def fake_user(authorization: str = Header(default=None)):
    if authorization != "Bearer good":
        raise HTTPException(status_code=401, detail="로그인이 필요해요")
    return USER


def client():
    return TestClient(build_app(SETTINGS, require_user=fake_user))


GOOD = {"Authorization": "Bearer good"}


def test_no_token_is_401():
    r = client().post("/v1/scan", json={"shelf_id": "s"})
    assert r.status_code == 401


def test_health_needs_no_token_and_says_stub():
    r = client().get("/health")
    assert r.status_code == 200 and r.json() == {"ok": True, "engine": "stub"}


def test_first_scan_returns_fixture_scan_1_marked_as_stub():
    r = client().post("/v1/scan", headers=GOOD, json={"shelf_id": "shelf-1", "plants": [], "scan_index": 0})
    assert r.status_code == 200
    body = r.json()
    first = FIXTURE["scans"][0]
    assert body["scan_id"].startswith("stub-") and body["shelf_id"] == "shelf-1"
    assert [i["item_id"] for i in body["items"]] == [i["item_id"] for i in first["items"]]
    assert [i["registration_status"] for i in body["items"]] == [i["registration_status"] for i in first["items"]]
    assert list(body["engine"]) == ["stub"] and "모델 아님" in body["engine"]["stub"]
    assert body["photo"] == first["photo"] and body["photo_size"] == first["photo_size"]
    assert body["taken_at"].startswith("20")


def test_scan_ids_are_unique():
    c = client()
    a = c.post("/v1/scan", headers=GOOD, json={"shelf_id": "s"}).json()["scan_id"]
    b = c.post("/v1/scan", headers=GOOD, json={"shelf_id": "s"}).json()["scan_id"]
    assert a != b


def test_own_photo_path_is_echoed_and_foreign_path_is_refused():
    c = client()
    own = f"{USER}/shelf/2026-12/p.jpg"
    assert c.post("/v1/scan", headers=GOOD, json={"shelf_id": "s", "photo_path": own}).json()["photo"] == own
    r = c.post("/v1/scan", headers=GOOD, json={"shelf_id": "s", "photo_path": "22222222-2222-2222-2222-222222222222/x.jpg"})
    assert r.status_code == 403 and r.json()["detail"] == MSG_FOREIGN_PHOTO


def test_second_scan_uses_the_callers_plant_ids_by_place():
    places = fixture_places(FIXTURE)
    # the caller's plants stand where the fixture expects its own plants
    mine = [{"plant_id": f"real-{fid}", "row": row, "slot": slot, "crop": "alocasia"} for fid, (row, slot) in places.items()]
    body = client().post("/v1/scan", headers=GOOD, json={"shelf_id": "s", "plants": mine, "scan_index": 1}).json()
    second = FIXTURE["scans"][1]
    for got, want in zip(body["items"], second["items"]):
        if want["plant_id"] is None:
            assert got["plant_id"] is None
        else:
            row, slot = places[want["plant_id"]]
            assert got["plant_id"] in {p["plant_id"] for p in mine if p["row"] == row and p["slot"] == slot}
    assert all(m.startswith("real-") for m in body["missing_now"]) and len(body["missing_now"]) == len(second["missing_now"])


def test_fixture_ids_without_a_plant_at_that_place_are_left_alone():
    request = ScanRequest(shelf_id="s", plants=[], scan_index=1)
    answer = stub_answer(FIXTURE, request, NOW)
    second = FIXTURE["scans"][1]
    assert [i["plant_id"] for i in answer["items"]] == [i["plant_id"] for i in second["items"]]
    assert answer["missing_now"] == second["missing_now"]


def test_scan_index_beyond_the_fixture_repeats_the_last_scan():
    answer = stub_answer(FIXTURE, ScanRequest(shelf_id="s", scan_index=9), NOW)
    assert len(answer["items"]) == len(FIXTURE["scans"][-1]["items"])


def test_the_fixture_itself_is_not_modified():
    before = json.dumps(FIXTURE, sort_keys=True)
    stub_answer(FIXTURE, ScanRequest(shelf_id="s", photo_path=f"{USER}/a.jpg", scan_index=1,
                                     plants=[{"plant_id": "x", "row": 3, "slot": 1}]), NOW)
    assert json.dumps(FIXTURE, sort_keys=True) == before


def test_bad_request_is_422():
    c = client()
    assert c.post("/v1/scan", headers=GOOD, json={}).status_code == 422
    assert c.post("/v1/scan", headers=GOOD, json={"shelf_id": "s", "scan_index": -1}).status_code == 422


def test_cors_allows_the_frontend_origin_for_post():
    r = client().options("/v1/scan", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST",
                                              "Access-Control-Request-Headers": "authorization,content-type"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"


# ---- expected_pots (D99, U1: flag only)


def test_count_fields_four_statuses():
    from api.scan_stub import count_fields

    items = [{}, {}, {}]
    assert count_fields(None, items) == {"expected_pots": None, "found_count": 3, "count_status": "not_given"}
    assert count_fields(3, items)["count_status"] == "match"
    assert count_fields(4, items)["count_status"] == "fewer"
    assert count_fields(2, items)["count_status"] == "more"


def test_expected_pots_is_echoed_and_boxes_do_not_change():
    plain = client().post("/v1/scan", headers=GOOD, json={"shelf_id": "s", "scan_index": 0}).json()
    typed = client().post("/v1/scan", headers=GOOD, json={"shelf_id": "s", "scan_index": 0, "expected_pots": 99}).json()
    assert plain["count_status"] == "not_given" and plain["expected_pots"] is None
    assert typed["expected_pots"] == 99 and typed["count_status"] == "fewer"
    assert typed["found_count"] == plain["found_count"] == len(FIXTURE["scans"][0]["items"])
    assert typed["items"] == plain["items"]


def test_expected_pots_must_be_an_integer_1_to_99():
    for bad in (0, 100, -1, 2.5, "3", True):
        r = client().post("/v1/scan", headers=GOOD, json={"shelf_id": "s", "expected_pots": bad})
        assert r.status_code == 422, bad
