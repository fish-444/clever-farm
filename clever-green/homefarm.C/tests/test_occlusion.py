"""phone_analysis.occlusion: cutting a gap, the two baselines and the score (synthetic lines)."""

import numpy as np

from phone_analysis import occlusion as oc


def test_cut_keeps_the_pieces_and_the_truth_joined():
    line = oc.resample([[0, 0], [200, 0]])
    before, hidden, after = oc.cut(line, 0.5, 0.3)
    assert np.allclose(before[-1], hidden[0]) and np.allclose(hidden[-1], after[0])
    assert abs(oc.arc_length(hidden) - 60) <= 1 and abs(oc.arc_length(before) - 70) <= 1


def test_straight_line_is_recovered_by_both_methods():
    line = oc.resample([[0, 0], [300, 0]])
    before, hidden, after = oc.cut(line, 0.5, 0.45)
    for method in oc.METHODS:
        s = oc.score(hidden, oc.predict(method, before, after, 20), width_px=10)
        assert s["max_px"] < 0.5 and abs(s["length_ratio"] - 1) < 0.02 and s["within_half_width_share"] == 1.0


def test_hermite_follows_a_bend_better_than_the_chord():
    t = np.linspace(0, np.pi / 2, 200)
    arc = oc.resample(np.stack([200 * np.sin(t), 200 - 200 * np.cos(t)], 1))   # quarter circle, radius 200
    before, hidden, after = oc.cut(arc, 0.5, 0.45)
    straight = oc.score(hidden, oc.predict("straight", before, after, 20), width_px=10)
    hermite = oc.score(hidden, oc.predict("hermite", before, after, 20), width_px=10)
    assert hermite["mean_px"] < straight["mean_px"] / 3
    assert straight["mean_px"] > 3                                               # the chord cuts the corner


def test_end_direction_points_out_of_the_piece():
    piece = oc.resample([[0, 0], [50, 0]])
    assert np.allclose(oc.end_direction(piece, True, 20), [1, 0]) and np.allclose(oc.end_direction(piece, False, 20), [-1, 0])
