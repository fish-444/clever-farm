from phone_analysis import box_rules as br


def box(x1, y1, x2, y2, conf):
    return {"x1": x1, "y1": y1, "x2": x2, "y2": y2, "conf": conf}


def test_weak_duplicate_is_dropped():
    strong, weak = box(0, 0, 100, 100, 0.59), box(5, 10, 100, 90, 0.26)   # IoU 0.76
    kept, dropped = br.drop_weak_duplicates([strong, weak])
    assert kept == [strong] and len(dropped) == 1 and dropped[0]["dropped_for"]["kept_index"] == 0


def test_confident_neighbour_is_kept():
    a, b = box(0, 0, 100, 100, 0.9), box(20, 0, 120, 100, 0.45)            # IoU 0.67 but the weaker is >= 0.4
    kept, dropped = br.drop_weak_duplicates([a, b])
    assert kept == [a, b] and dropped == []


def test_small_overlap_is_kept():
    a, b = box(0, 0, 100, 100, 0.9), box(60, 0, 160, 100, 0.3)             # IoU 0.25
    kept, _ = br.drop_weak_duplicates([a, b])
    assert len(kept) == 2


def test_order_is_kept_and_only_weaker_goes():
    w, s = box(5, 10, 100, 90, 0.26), box(0, 0, 100, 100, 0.59)
    kept, dropped = br.drop_weak_duplicates([w, s])
    assert kept == [s] and dropped[0]["conf"] == 0.26
