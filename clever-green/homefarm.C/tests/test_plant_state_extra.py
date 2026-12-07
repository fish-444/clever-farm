import numpy as np

from phone_analysis import plant_state_extra as ex

FC = {"min_px": 50, "vari_min_denominator": 0.05, "fragment_min_px": 25, "colour_columns": ["R", "G", "B", "r", "g", "b", "exg", "gli", "vari", "hue_deg", "sat", "val", "L", "a", "b_lab", "chroma"]}


def test_pixel_matrix_green_and_scale_invariance():
    px = np.array([[60, 140, 50], [30, 70, 25]], np.uint8)   # same chromaticity, half the brightness
    m = ex.pixel_matrix(px, FC)
    c = {n: m[:, i] for i, n in enumerate(FC["colour_columns"])}
    assert c["exg"][0] > 0.2 and abs(c["exg"][0] - c["exg"][1]) < 0.02       # ExG does not follow brightness
    assert c["val"][0] > c["val"][1] and c["L"][0] > c["L"][1]               # value and L* do
    assert abs(c["gli"][0] - (2 * 140 - 60 - 50) / (2 * 140 + 60 + 50)) < 1e-9
    assert 70 < c["hue_deg"][0] < 130


def test_vari_left_out_when_denominator_small():
    m = ex.pixel_matrix(np.array([[100, 100, 200]], np.uint8), FC)   # G + R - B = 0
    assert np.isnan(m[0, FC["colour_columns"].index("vari")])


def test_shape_disc_and_bar():
    disc = np.zeros((60, 60), bool); cv = __import__("cv2"); cv.circle(disc.view(np.uint8), (30, 30), 20, 1, -1)
    d = ex.shape_values(disc, FC)
    assert d["shape_measured"] and d["solidity"] > 0.97 and d["circularity"] > 0.85 and d["aspect"] < 1.1 and d["fragments"] == 1
    bar = np.zeros((60, 60), bool); bar[25:35, 5:55] = True
    b = ex.shape_values(bar, FC)
    assert b["aspect"] > 4.5 and b["circularity"] < d["circularity"]


def test_shape_too_small_not_measured():
    tiny = np.zeros((20, 20), bool); tiny[5:8, 5:8] = True
    assert ex.shape_values(tiny, FC)["shape_measured"] is False
