import cv2
import numpy as np

from phone_analysis import organ_g4r2

LC = {"min_component_px": 100, "min_path_px": 40, "simplify_px": 3.0, "min_width_px": 2, "prune": {"spur_ratio": 1.0, "support_min_px": 6}}


def test_one_band_gives_one_line_starting_at_the_lower_end():
    prob = np.zeros((300, 200), np.uint8)
    cv2.line(prob, (100, 40), (100, 260), 230, thickness=9)
    lines = organ_g4r2.lines_from_prob(prob, 0.5, LC)
    assert len(lines) == 1
    pts = lines[0]["points_work"]
    assert pts[0][1] > pts[-1][1]                       # lower end first
    assert 6 <= lines[0]["width_work"] <= 12
    assert len(pts) <= 3                                 # a straight band simplifies to its ends


def test_small_blobs_and_low_probability_are_dropped():
    prob = np.zeros((300, 300), np.uint8)
    cv2.circle(prob, (50, 50), 4, 255, -1)               # < min_component_px
    cv2.line(prob, (150, 20), (150, 280), 100, thickness=9)   # below the 0.5 threshold
    assert organ_g4r2.lines_from_prob(prob, 0.5, LC) == []


def test_branched_component_gives_several_lines():
    prob = np.zeros((400, 400), np.uint8)
    cv2.line(prob, (200, 380), (200, 200), 255, thickness=9)
    cv2.line(prob, (200, 200), (80, 40), 255, thickness=9)
    cv2.line(prob, (200, 200), (320, 40), 255, thickness=9)
    assert len(organ_g4r2.lines_from_prob(prob, 0.5, LC)) == 3


def test_assign_by_most_points_and_none_outside():
    items = [{"item_id": "a", "crop": [0, 0, 100, 100]}, {"item_id": "b", "crop": [100, 0, 200, 100]}]
    assert organ_g4r2.assign([[90, 10], [110, 10], [150, 10]], items)["item_id"] == "b"
    assert organ_g4r2.assign([[10, 10], [120, 10]], items)["item_id"] == "a"   # tie -> first item
    assert organ_g4r2.assign([[500, 500]], items) is None
