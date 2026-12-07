"""phone_analysis.organ_g4 and the G4 kernel's pieces (folds, rasterising, metrics, soft skeleton, tiled map-back)."""

import importlib.util

import numpy as np
import pytest

from phone_analysis import common
from phone_analysis import organ_g4 as g4

spec = importlib.util.spec_from_file_location("organ_axial_kernel", common.REPO_ROOT / "phone_analysis" / "kaggle" / "organ_axial_kernel.py")
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)


def test_folds_keep_photos_whole_and_balance_lines():
    photos = [{"file_id": f"p{i}", "n_lines": n} for i, n in enumerate([30, 19, 19, 14, 9, 8, 7, 6, 5, 5, 4, 3, 3, 2, 1, 1, 0, 0])]
    folds = g4.assign_folds(photos, 5, 1)
    assert set(folds) == {p["file_id"] for p in photos} and set(folds.values()) == {1, 2, 3, 4, 5}
    per = {f: sum(p["n_lines"] for p in photos if folds[p["file_id"]] == f) for f in range(1, 6)}
    assert max(per.values()) - min(per.values()) <= 11
    assert g4.assign_folds(photos, 5, 1) == folds                     # same seed, same folds


def test_scale_points_from_crop_to_work():
    assert g4.scale_pts([[10, 20]], [100, 200], 0.5) == [[55.0, 110.0]]


def test_rasterise_truth_valid_and_centreline():
    photo = {"lines": [{"points_work": [[10, 50], [90, 50]], "width_work": 5}], "valid_regions_work_xyxy": [[0, 0, 60, 100]]}
    truth, valid, centre = K.rasterise(photo, (100, 100))
    assert truth[50, 20] == 1 and truth[47, 20] == 1 and truth[40, 20] == 0
    assert valid[50, 59] and not valid[50, 61]
    assert centre[50, 30] and not centre[50, 80] and not centre[48, 30]          # centreline only inside the valid region


def test_metrics_count_a_false_bridge():
    truth = np.zeros((60, 100), np.uint8)
    truth[10, 10:90] = 1
    truth[50, 10:90] = 1
    pred = truth.astype(bool).copy()
    pred[10:51, 50] = True                                              # joins the two truth lines
    valid = np.ones_like(pred)
    m = K.metrics(pred, truth, valid, truth.astype(bool))
    assert m["false_bridges"] == 1 and m["truth_components"] == 2 and m["pred_components"] == 1 and m["centreline_recall"] == 1.0


torch = pytest.importorskip("torch")


def test_soft_skeleton_of_a_thick_bar_is_thin():
    x = torch.zeros(1, 1, 40, 40)
    x[0, 0, 15:24, 5:35] = 1.0
    sk = K.soft_skeleton(x, 10)[0, 0].numpy()
    assert sk[19, 10:30].max() > 0.5 and sk[15, 10:30].max() < 0.5 and (sk > 0.5).sum() < x.sum().item() / 3


def test_tiled_prediction_maps_back_to_the_region():
    class Constant(torch.nn.Module):                                    # logit 5 everywhere: averaged overlaps must stay sigmoid(5)
        def forward(self, x):
            return x[:, :1] * 0 + 5.0
    img = np.zeros((300, 700, 3), np.uint8)
    prob = K.predict_tiled(Constant(), img, (100, 50, 650, 290), 128, 96, torch.device("cpu"))
    assert prob.shape == (240, 550) and np.allclose(prob, 1 / (1 + np.exp(-5)), atol=1e-3)
