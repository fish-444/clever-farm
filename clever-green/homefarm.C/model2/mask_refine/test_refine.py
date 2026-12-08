"""Self-check of refine.py with a fake SAM predictor. Run: python -m pytest model2/mask_refine/test_refine.py -q"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import refine as rf  # noqa: E402

H, W = 60, 80


class FakeSam:
    """Logit > 0 on a disc of radius 20 around the box centre (spills outside the box); negative points cut a
    radius-6 hole, positive points add a radius-6 disc."""

    def __init__(self):
        self.calls = 0

    def set_image(self, rgb):
        pass

    def predict(self, box, multimask_output, return_logits, point_coords=None, point_labels=None):
        self.calls += 1
        yy, xx = np.mgrid[:H, :W]
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        logit = 20.0 - np.hypot(xx - cx, yy - cy)
        for (px, py), lab in zip(point_coords if point_coords is not None else [], point_labels if point_labels is not None else []):
            d = 6.0 - np.hypot(xx - px, yy - py)
            logit = np.maximum(logit, d) if lab else np.where(d > 0, -d, logit)
        return logit[None], np.array([0.9]), None


def test_switch_default_off(monkeypatch):
    monkeypatch.delenv(rf.MODE_ENV, raising=False)
    assert rf.mode() == "off"
    monkeypatch.setenv(rf.MODE_ENV, "inbox")
    assert rf.mode() == "inbox"
    monkeypatch.setenv(rf.MODE_ENV, "yes")
    assert rf.mode() == "off"


def test_bounds_are_pixel_centres_inside_the_box():
    assert rf.box_bounds([10.2, 5.0, 20.6, 9.4], H, W) == (5, 9, 10, 21)   # y 5..8, x 10..20
    assert rf.box_bounds([-3, -3, 500, 500], H, W) == (0, H, 0, W)


def test_masks_never_leave_the_box_and_neg_points_work():
    boxes = [[10, 10, 40, 40], [25, 25, 70, 55]]          # box 1 centre (47.5, 40) not in box 0; box 0 centre (25,25) in box 1
    sam = FakeSam()
    masks = rf.refine_masks(sam, np.zeros((H, W, 3), np.uint8), boxes, [0.9, 0.5], steps="1234", overlap_rule="distance")
    for m, b in zip(masks, boxes):
        y0, y1, x0, x1 = rf.box_bounds(b, H, W)
        outside = m.copy()
        outside[y0:y1, x0:x1] = False
        assert not outside.any()
        assert m.any()
    assert not (masks[0] & masks[1]).any()                 # overlap resolved: one owner per pixel
    r = rf.run_type(FakeSam(), [[30, 30, 50, 50], [25, 25, 70, 55]], H, W, negs=("centres",))
    assert r[1]["neg"]["centres"] == [(40.0, 40.0)]
    assert r[1]["s1"][40, 40] and not r[1]["s12"]["centres"][40, 40]


def test_rle_round_trip_and_holes():
    m = np.zeros((H, W), bool)
    m[10:30, 10:30] = True
    m[15:17, 15:17] = False                                 # 4 px hole
    m[10:12, 20:22] = False                                 # notch on the box border: not a hole
    b = rf.box_bounds([10, 10, 30, 30], H, W)
    assert (rf.unrle(rf.rle(m, b), H, W) == m).all()
    f = rf.fill_small_holes(m, b, 10)
    assert f[15:17, 15:17].all() and not f[10:12, 20:22].any()
    assert not rf.fill_small_holes(m, b, 3)[15:17, 15:17].any()
    assert rf.edge_sides(m, b) == ["left", "top", "right", "bottom"]
    full = np.ones((H, W), bool)
    assert (rf.unrle(rf.rle(full, b), H, W) == rf.clip(full, b)).all()   # crop starting with a 1-run


def test_distance_rule_gives_each_pixel_to_the_nearer_centroid():
    a = np.zeros((H, W), bool)
    b = np.zeros((H, W), bool)
    a[0:20, 0:30] = True
    b[0:20, 20:60] = True
    ra, rb, rc = rf.resolve_by_distance([a, b, np.zeros((H, W), bool)])
    assert not rc.any()
    assert not (ra & rb).any() and ((ra | rb) == (a | b)).all()
    assert ra[5, 21] and rb[5, 29]                          # centroids x = 14.5 and 39.5


def test_crf_runs_on_step3_prob_with_guard_and_stays_in_box(monkeypatch):
    """Stand-in denseCRF (argmax of the unary): checks the plumbing, not SimpleCRF itself."""
    import types
    seen = []
    fake = types.SimpleNamespace(densecrf=lambda I, P, param: seen.append((I.shape, P.shape, param)) or P.argmax(axis=2).astype(np.uint8))
    monkeypatch.setitem(sys.modules, "denseCRF", fake)
    boxes = [[10, 10, 40, 40], [25, 25, 70, 55]]
    with_crf = rf.refine_masks(FakeSam(), np.zeros((H, W, 3), np.uint8), boxes, [0.9, 0.5], steps="1234",
                               overlap_rule="score", crf=(10, 80, 13, 3, 3, 5))
    assert len(seen) == 2 and seen[0][2] == (10, 80, 13, 3, 3, 5) and seen[0][1][2] == 2
    for m, b in zip(with_crf, boxes):
        y0, y1, x0, x1 = rf.box_bounds(b, H, W)
        assert seen and m.any() and not m[:y0].any() and not m[:, :x0].any() and not m[y1:].any() and not m[:, x1:].any()
    # guard: box 1's confident pixels inside box 0 can never be box 0's after CRF
    r = rf.run_type(FakeSam(), boxes, H, W, keep_prob=True)
    key = ("centres", 0.3, 0.7, 4)
    bn = [rf.box_bounds(b, H, W) for b in boxes]
    m0 = rf.crf_masks(np.zeros((H, W, 3), np.uint8), [x["p123"][key] for x in r], bn, (1, 1, 1, 1, 1, 1), 0.7)[0]
    p1 = np.zeros((H, W)); p1[bn[1][0]:bn[1][1], bn[1][2]:bn[1][3]] = r[1]["p123"][key]
    assert not (m0 & (p1 > 0.7)).any()
