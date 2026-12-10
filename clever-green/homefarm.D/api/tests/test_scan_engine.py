"""Tests for api/scan_engine.py with the models replaced by fixed boxes (no torch needed).

Run from homefarm.D:  python -m pytest api/tests -q
"""

import io
import json
import sys
from pathlib import Path

from fastapi import Header, HTTPException
from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from api.scan_engine import (  # noqa: E402
    LOW_CONFIDENCE, MSG_NOT_READY, MSG_TOO_BIG, REASON_EDGE, REASON_GRID, REASON_SHARED, REASON_WIDE,
    Det, Grid, ModelsMissing, build_app, build_scan, leaf_counts, load_engine, place_of, read_manifest,
)
from api.scan_stub import MSG_FOREIGN_PHOTO, PlantIn  # noqa: E402
from api.supabase_auth import AuthSettings  # noqa: E402

USER = "11111111-1111-1111-1111-111111111111"
SETTINGS = AuthSettings(supabase_url="https://example.supabase.co", publishable_key="k", allowed_origins=[])
GOOD = {"Authorization": "Bearer good"}
SIZE = (1000, 800)
GRID = Grid(rows=2, slots=3)


def cell(row, slot, conf=0.9, rows=2, slots=3, w=900, h=600, x0=50, y0=100):
    """A box in the middle of a cell of a full rows x slots grid drawn inside (x0, y0, x0+w, y0+h)."""
    cw, ch = w / slots, h / rows
    left = x0 + (slot - 1) * cw
    top = y0 + (rows - row) * ch  # row 1 = bottom
    return Det((left + 10, top + 10, left + cw - 10, top + ch - 10), conf)


def full_grid():
    return [cell(r, s) for r in (1, 2) for s in (1, 2, 3)]


def plant(pid, row, slot):
    return PlantIn(plant_id=pid, row=row, slot=slot, crop="alocasia")


# ---- places


def test_full_grid_gets_every_place_once():
    places = place_of([d.box for d in full_grid()], 2, 3)
    assert [(r, s) for r, s, _ in places] == [(1, 1), (1, 2), (1, 3), (2, 1), (2, 2), (2, 3)]
    assert all(m > 0.8 for _, _, m in places)


def test_row_1_is_the_bottom_and_slot_1_the_left():
    top_right, bottom_left = cell(2, 3), cell(1, 1)
    assert [(r, s) for r, s, _ in place_of([top_right.box, bottom_left.box], 2, 3)] == [(2, 3), (1, 1)]


def test_empty_places_keep_the_others_where_they_are_when_the_corners_are_filled():
    dets = [cell(1, 1), cell(2, 3), cell(1, 2)]  # (1,3), (2,1), (2,2) empty
    assert [(r, s) for r, s, _ in place_of([d.box for d in dets], 2, 3)] == [(1, 1), (2, 3), (1, 2)]


def test_no_boxes_no_places():
    assert place_of([], 2, 3) == []


# ---- leaves


def test_leaf_counts_by_centre_and_innermost_canopy():
    outer, inner = (0, 0, 100, 100), (10, 10, 40, 40)
    leaves = [(20, 20, 30, 30), (60, 60, 70, 70), (200, 200, 210, 210), (35, 35, 45, 45)]  # last: centre 40,40 in both
    assert leaf_counts([outer, inner], leaves) == [1, 2]


# ---- items, matches, missing, needs_check


def test_clean_full_grid_is_auto_new_plants_without_pots():
    items, missing, _ = build_scan(full_grid(), [], SIZE, GRID, [])
    assert missing == []
    assert {i["registration_status"] for i in items} == {"auto"}
    assert {i["match"] for i in items} == {"new_plant"}
    assert all(i["pot_box"] is None and i["association"] == "canopy_without_pot" for i in items)
    # no crop classifier yet: never "alocasia", and no detector score passed off as a crop score
    assert all(i["crop_type"] == "other" and i["crop_prob"] is None for i in items)
    assert all(i["confidence_parts"]["crop"] is None and i["confidence_parts"]["detector"] == 0.9 for i in items)
    assert all(i["confidence_parts"]["association"] == 0.0 for i in items)
    assert all(i["slot_reason"] is None for i in items)


def test_same_plant_ambiguous_and_missing():
    dets = [cell(1, 1), cell(1, 2), cell(2, 3), cell(2, 1)]
    plants = [plant("a", 1, 1), plant("b", 1, 2), plant("c", 1, 2), plant("gone", 2, 2), plant("nowhere", None, None)]
    items, missing, _ = build_scan(dets, [], SIZE, GRID, plants)
    by_place = {(i["row"], i["slot"]): i for i in items}
    assert by_place[(1, 1)]["match"] == "same_plant" and by_place[(1, 1)]["plant_id"] == "a"
    amb = by_place[(1, 2)]
    assert amb["match"] == "ambiguous" and amb["candidate_plant_ids"] == ["b", "c"] and amb["registration_status"] == "needs_check"
    assert by_place[(2, 3)]["match"] == "new_plant"
    assert missing == ["gone"]


def test_two_boxes_in_one_place_are_asked():
    a, b = cell(1, 1), cell(1, 1)
    b.box = (b.box[0] + 5, b.box[1], b.box[2] - 5, b.box[3])
    dets = [a, b, cell(2, 3)]
    items, _, _ = build_scan(dets, [], SIZE, GRID, [plant("p", 1, 1)])
    shared = [i for i in items if (i["row"], i["slot"]) == (1, 1)]
    assert len(shared) == 2
    assert all(REASON_SHARED in i["slot_reason"] and i["registration_status"] == "needs_check" for i in shared)
    assert all(i["match"] == "ambiguous" and i["candidate_plant_ids"] == ["p"] for i in shared)


def test_low_confidence_is_asked():
    dets = full_grid()
    dets[0].conf = LOW_CONFIDENCE - 0.01
    items, _, _ = build_scan(dets, [], SIZE, GRID, [])
    assert items[0]["registration_status"] == "needs_check" and items[0]["slot_reason"] is None
    assert items[1]["registration_status"] == "auto"


def test_box_much_wider_than_a_slot_is_asked():
    dets = full_grid()
    wide = dets[0]
    wide.box = (wide.box[0], wide.box[1], wide.box[0] + 560, wide.box[3])  # about two slots wide
    items, _, _ = build_scan(dets, [], SIZE, GRID, [])
    assert REASON_WIDE in items[0]["slot_reason"] and items[0]["registration_status"] == "needs_check"


def test_box_cut_by_the_photo_edge_is_asked():
    dets = [Det((0, 300, 200, 500), 0.9), cell(1, 2), cell(2, 3)]
    items, _, _ = build_scan(dets, [], SIZE, GRID, [])
    assert REASON_EDGE in items[0]["slot_reason"] and items[0]["registration_status"] == "needs_check"
    assert REASON_EDGE not in (items[1]["slot_reason"] or "")


def test_leaf_count_is_on_each_item():
    dets = full_grid()
    b = dets[0].box
    leaf = (b[0] + 5, b[1] + 5, b[0] + 25, b[1] + 25)
    items, _, _ = build_scan(dets, [leaf, leaf], SIZE, GRID, [])
    assert items[0]["leaf_count"] == 2 and items[1]["leaf_count"] == 0


def test_no_plants_found_trusts_nothing():
    items, missing, trusted = build_scan([], [], SIZE, GRID, [plant("a", 1, 1)])
    assert items == [] and missing == [] and trusted is False


# ---- grid trust (D69): an empty edge row / column must not shift plants silently

G35 = Grid(rows=3, slots=5)


def cell35(row, slot):
    return cell(row, slot, rows=3, slots=5, w=1000, h=600, x0=0, y0=100)


def placed35():
    return [plant(f"p{r}{s}", r, s) for r in (1, 2, 3) for s in range(1, 6)]


def test_full_3x5_is_trusted_and_auto():
    dets = [cell35(r, s) for r in (1, 2, 3) for s in range(1, 6)]
    items, missing, trusted = build_scan(dets, [], (1200, 900), G35, placed35())
    assert trusted and missing == []
    assert all(i["match"] == "same_plant" and i["plant_id"] == f"p{i['row']}{i['slot']}" for i in items)
    assert {i["registration_status"] for i in items} == {"auto"}


def test_first_scan_of_an_empty_greenhouse_still_auto_registers():
    dets = [cell35(r, s) for r in (1, 2, 3) for s in range(1, 6)]
    items, _, trusted = build_scan(dets, [], (1200, 900), G35, [])
    assert trusted and {i["registration_status"] for i in items} == {"auto"}


def assert_untrusted(true_places):
    """Boxes at true_places of a fully planted 3x5 shelf: nothing auto, no same_plant, the true plant is offered."""
    items, missing, trusted = build_scan([cell35(r, s) for r, s in true_places], [], (1200, 900), G35, placed35())
    assert trusted is False and missing == [] and len(items) == len(true_places)
    assert all(i["registration_status"] == "needs_check" and i["match"] != "same_plant" for i in items)
    assert all(REASON_GRID in i["slot_reason"] and i["confidence_parts"]["slot"] == 0 for i in items)
    for i, (r, s) in zip(items, true_places):
        assert f"p{r}{s}" in i["candidate_plant_ids"]


def test_right_column_empty_is_not_trusted():
    assert_untrusted([(r, s) for r in (1, 2, 3) for s in range(1, 5)])  # 12 boxes, 15 placed plants


def test_front_row_empty_is_not_trusted():
    assert_untrusted([(r, s) for r in (2, 3) for s in range(1, 6)])  # 10 boxes, row 1 empty


def test_one_by_one_with_one_box_is_trusted():
    items, _, trusted = build_scan([cell(1, 1, rows=1, slots=1)], [], SIZE, Grid(rows=1, slots=1), [plant("a", 1, 1)])
    assert trusted and items[0]["match"] == "same_plant" and items[0]["registration_status"] == "auto"


# ---- server


class FakeEngine:
    def __init__(self, dets):
        self.dets = dets

    def detect(self, image):
        return self.dets, []

    def describe(self):
        return {"canopy": "canopy_detector_v14 v1 (c63633c8)", "limits": "알로카시아만"}


def fake_user(authorization: str = Header(default=None)):
    if authorization != "Bearer good":
        raise HTTPException(status_code=401, detail="로그인이 필요해요")
    return USER


def jpeg(size=SIZE):
    buf = io.BytesIO()
    Image.new("RGB", size, "green").save(buf, "JPEG")
    return buf.getvalue()


def client(engine=FakeEngine(full_grid()), photo=None, error=None):
    seen = {}

    def fetch(path, token):
        seen["path"], seen["token"] = path, token
        return photo if photo is not None else jpeg()

    c = TestClient(build_app(SETTINGS, engine=engine, engine_error=error, require_user=fake_user, fetch_photo=fetch))
    return c, seen


def body(**kw):
    out = {"shelf_id": "gh", "photo_path": f"{USER}/gh/2026-12/a.jpg", "plants": [], "grid": {"rows": 2, "slots": 3}}
    out.update(kw)
    return out


def test_no_token_is_401():
    c, _ = client()
    assert c.post("/v1/scan", json=body()).status_code == 401


def test_foreign_photo_is_403_and_never_fetched():
    c, seen = client()
    r = c.post("/v1/scan", headers=GOOD, json=body(photo_path="22222222-2222-2222-2222-222222222222/x.jpg"))
    assert r.status_code == 403 and r.json()["detail"] == MSG_FOREIGN_PHOTO and seen == {}
    r = c.post("/v1/scan", headers=GOOD, json=body(photo_path=f"{USER}/../2222/x.jpg"))
    assert r.status_code == 403


def test_scan_answers_the_contract_shape_with_the_callers_token():
    c, seen = client()
    r = c.post("/v1/scan", headers=GOOD, json=body())
    assert r.status_code == 200
    out = r.json()
    assert seen == {"path": f"{USER}/gh/2026-12/a.jpg", "token": "good"}
    assert out["photo_size"] == {"w": 1000, "h": 800} and out["shelf_id"] == "gh"
    assert len(out["items"]) == 6 and out["summary"] == {"by_status": {"auto": 6}, "by_match": {"new_plant": 6}}
    assert "stub" not in out["engine"] and out["engine"]["limits"]
    assert out["grid_trusted"] is True


def test_exif_rotation_gives_the_upright_size():
    buf = io.BytesIO()
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90
    Image.new("RGB", (1000, 800)).save(buf, "JPEG", exif=exif)
    c, _ = client(photo=buf.getvalue())
    assert c.post("/v1/scan", headers=GOOD, json=body()).json()["photo_size"] == {"w": 800, "h": 1000}


def test_too_big_photo_is_refused_in_korean():
    c, _ = client(photo=b"x" * (20 * 1024 * 1024 + 1))
    r = c.post("/v1/scan", headers=GOOD, json=body())
    assert r.status_code == 413 and r.json()["detail"] == MSG_TOO_BIG


def test_no_grid_means_no_slots_and_no_matching():
    c, _ = client()
    r = c.post("/v1/scan", headers=GOOD, json=body(grid=None))
    assert r.status_code == 200
    j = r.json()
    assert j["missing_now"] == [] and j["grid_trusted"] is True
    assert all(it["match"] == "new_plant" and it["row"] == 1 for it in j["items"])
    assert [it["slot"] for it in j["items"]] == list(range(1, len(j["items"]) + 1))


def test_missing_models_say_so_and_never_answer_fake():
    c, _ = client(engine=None, error="weights missing: canopy_detector_v14/last.pt")
    h = c.get("/health").json()
    assert h["ok"] is False and "weights missing" in h["error"]
    r = c.post("/v1/scan", headers=GOOD, json=body())
    assert r.status_code == 503 and r.json()["detail"] == MSG_NOT_READY


def test_load_engine_reports_a_missing_folder_or_bad_weights(tmp_path):
    assert load_engine(None)[1] == "CG_MODELS_DIR is not set"
    engine, error, _ = load_engine(str(tmp_path))
    assert engine is None and "manifest.json" in error
    (tmp_path / "w").mkdir()
    (tmp_path / "w" / "c.pt").write_bytes(b"not the weights")
    (tmp_path / "manifest.json").write_text(json.dumps({"models": [
        {"role": "canopy", "file": "w/c.pt", "sha256": "0" * 64},
        {"role": "leaf", "file": "w/l.pt", "sha256": "0" * 64},
    ]}), encoding="utf-8")
    try:
        read_manifest(tmp_path)
        raise AssertionError("bad sha256 accepted")
    except ModelsMissing as exc:
        assert "sha256" in str(exc)


def test_build_scan_without_grid_ignores_known_plants():
    dets = full_grid()
    items, missing, trusted = build_scan(dets, [], SIZE, None, [plant("p", 1, 1)])
    assert trusted and missing == [] and all(it["match"] == "new_plant" for it in items)
    assert not any("칸" in (it["slot_reason"] or "") for it in items if it["slot_reason"])


def test_expected_pots_echo_and_status_without_changing_items():
    c, _ = client()
    plain = c.post("/v1/scan", headers=GOOD, json=body()).json()
    assert (plain["expected_pots"], plain["found_count"], plain["count_status"]) == (None, 6, "not_given")
    for typed, status in ((6, "match"), (7, "fewer"), (5, "more")):
        out = c.post("/v1/scan", headers=GOOD, json=body(expected_pots=typed)).json()
        assert (out["expected_pots"], out["found_count"], out["count_status"]) == (typed, 6, status)
        assert out["items"] == plain["items"] and out["missing_now"] == plain["missing_now"]
    # empty field = the answer of before this change, plus the three count fields
    assert set(plain) - {"expected_pots", "found_count", "count_status"} == {
        "scan_id", "photo", "photo_size", "taken_at", "shelf_id", "engine", "items", "missing_now", "grid_trusted", "summary"}


def test_expected_pots_out_of_range_is_422():
    c, _ = client()
    for bad in (0, 100, 1.5, "4"):
        assert c.post("/v1/scan", headers=GOOD, json=body(expected_pots=bad)).status_code == 422
