"""phone_analysis.organ_pipeline: one photo -> one JSON, with fake providers (no model is loaded)."""

import json

import numpy as np
from PIL import Image

from phone_analysis import organ_pipeline as op
from phone_analysis import organs

RULE = {"min_depth_diff_share": 0.2, "status_when_met": "inferred", "status_otherwise": "unresolved"}


def test_front_back_rule():
    assert op.front_back(0.9, 0.5, 1.0, RULE)["in_front"] == "a" and op.front_back(0.9, 0.5, 1.0, RULE)["status"] == "inferred"
    assert op.front_back(0.5, 0.9, 1.0, RULE)["in_front"] == "b"
    small = op.front_back(0.55, 0.5, 1.0, RULE)
    assert small["status"] == "unresolved" and small["in_front"] is None
    assert op.front_back(1, 0, 0.0, RULE)["status"] == "unresolved"


class Fake(op.Providers):
    """Two plants side by side; the right plant is nearer (depth grows to the right)."""

    def plants(self, image):
        return [{"x1": 0, "y1": 0, "x2": 95, "y2": 100, "conf": 0.9, "model_name": "fake_canopy", "model_version": "t"},
                {"x1": 105, "y1": 0, "x2": 200, "y2": 100, "conf": 0.8, "model_name": "fake_canopy", "model_version": "t"}], {"name": "fake"}

    def leaves(self, image):
        return [{"x1": 10, "y1": 10, "x2": 60, "y2": 60, "conf": 0.7, "model_name": "fake_leaf", "model_version": "t"},
                {"x1": 140, "y1": 10, "x2": 190, "y2": 60, "conf": 0.7, "model_name": "fake_leaf", "model_version": "t"}], {"name": "fake"}

    def masks(self, image, boxes):
        return [[[[b["x1"], b["y1"]], [b["x2"], b["y1"]], [b["x2"], b["y2"]], [b["x1"], b["y2"]]]] for b in boxes], {"name": "fake_sam"}

    def depth(self, rgb):
        v, u = np.mgrid[0:50, 0:100]
        return (u / 100).astype(np.float32), {"native_hw": [50, 100], "backend": "fake"}


def test_analyze_gives_plants_depth_order_and_not_available_petioles(tmp_path):
    photo = tmp_path / "p.jpg"
    Image.new("RGB", (200, 100), (60, 120, 60)).save(photo)
    cfg = organs.load()
    out = op.analyze(photo, cfg, providers=Fake(cfg))
    json.dumps(out)                                                            # JSON-ready
    assert out["schema"] == "homefarm-c-organ-scan-1" and len(out["plants"]) == 2
    p1, p2 = out["plants"]
    assert p1["leaf_ids"] == ["l001"] and p2["leaf_ids"] == ["l002"]
    assert p2["depth_rank_nearest_first"] == 1 and p1["depth_rank_nearest_first"] == 2
    pair = out["plant_front_back"][0]
    assert pair["status"] == "inferred" and pair["in_front"] == "p02" and pair["diff_over_spread"] < -0.2
    assert out["petioles"]["status"] == "not_available" and out["petioles"]["reason"] == "needs trained model"
    assert out["attachments"]["status"] == "not_available" and out["plant_bases"]["status"] == "not_available"
    assert all(l["validation"] == "model_estimate_unvalidated" for l in out["leaf_blades"])


def test_no_plant_box_falls_back_to_the_whole_photo(tmp_path):
    photo = tmp_path / "p.jpg"
    Image.new("RGB", (200, 100)).save(photo)
    cfg = organs.load()

    class NoPlant(Fake):
        def plants(self, image):
            return [], {"name": "fake"}
    out = op.analyze(photo, cfg, providers=NoPlant(cfg))
    assert len(out["plants"]) == 1 and out["plants"][0]["status"] == "unresolved" and out["plants"][0]["box_xyxy"] == [0.0, 0.0, 200.0, 100.0]
    assert out["plant_front_back"] == []
