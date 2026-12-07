"""Tests of the foliage auto-draft run (prompt section 8)."""

import json

import cv2
import numpy as np
import pytest

from phone_analysis import common, masks
from phone_analysis.foliage_draft import boxes, canopy_v14, checks, dataset, groups, kernels, leaf_filter, run

CFG = run.load()
CONFIG = common.load(common.REPO_ROOT / "config" / "config.json")
PKG = common.REPO_ROOT / "phone_analysis" / "foliage_draft"


def disc_polygon(cx, cy, r, n=64):
    return [[cx + r * np.cos(t), cy + r * np.sin(t)] for t in np.linspace(0, 2 * np.pi, n, endpoint=False)]


# ---- no human writes
def test_no_human_writes(tmp_path):
    with pytest.raises(PermissionError):
        run.write_new(tmp_path / "labels" / "x" / "human" / "a.json", {})
    for folder in (run.canopy_dir(CFG), run.leaf_dir(CFG), run.run_dir(CFG)):
        assert "human" not in [p.lower() for p in folder.parts]
    run.write_new(tmp_path / "auto" / "a.json", {"ok": 1})
    with pytest.raises(run.WouldOverwrite):
        run.write_new(tmp_path / "auto" / "a.json", {"ok": 2})


# ---- box-limited SAM
def _sam_doc(polys, box, crop):
    return {"canopies": [{"canopy_id": "p_c01", "box": box, "crop_box": crop,
                          "crop_at_photo_edge": {"left": False, "top": False, "right": False, "bottom": False},
                          "masks": [{"polygons": [p], "predicted_iou": 0.95, "stability_score": 0.97} for p in polys]}]}


def test_mask_with_centre_outside_box_is_dropped():
    doc = _sam_doc([disc_polygon(300, 300, 40), disc_polygon(520, 300, 40)], [200, 200, 450, 450], [150, 150, 600, 500])
    rows = leaf_filter.measure_photo(doc, (1000, 800), 0.5, leaf_filter.clean_params(CONFIG), CFG["sam"])
    assert rows[0]["stage"] == "measured"
    assert rows[1]["stage"] == "dropped" and rows[1]["drop_reason"] == "centre_outside_box"


# ---- same clean-up
def test_same_cleanup_function_and_parameters(monkeypatch):
    assert leaf_filter.clean_params(CONFIG) is CONFIG["thresholds"]["leaf_colour"]["mask"]
    calls = []
    original = masks.clean
    monkeypatch.setattr(masks, "clean", lambda m, o, c: calls.append((o, c)) or original(m, o, c))
    _, _, info = leaf_filter.clean_instance([disc_polygon(100, 100, 50)], (300, 300), leaf_filter.clean_params(CONFIG))
    assert calls and calls[0] == (info["open_px"], info["close_px"])
    assert (info["open_px"], info["close_px"]) == masks.kernel_sizes(info["raw_area_px"], CONFIG["thresholds"]["leaf_colour"]["mask"])


# ---- group clustering
def test_group_clustering_splits_pale_and_green_and_marks_boundary():
    rows = []
    for i in range(6):
        rows.append({"canopy_id": f"pale{i}", "pale_share": 0.40 + 0.01 * i, "chroma_median": 15 + i * 0.2, "bright_lowsat_share": 0.30, "leaves_measured": 5})
        rows.append({"canopy_id": f"green{i}", "pale_share": 0.02 + 0.005 * i, "chroma_median": 40 + i * 0.2, "bright_lowsat_share": 0.01, "leaves_measured": 5})
    rows.append({"canopy_id": "middle", "pale_share": 0.21, "chroma_median": 27.5, "bright_lowsat_share": 0.155, "leaves_measured": 5})
    rows.append({"canopy_id": "few", "pale_share": 0.5, "chroma_median": 10, "bright_lowsat_share": 0.4, "leaves_measured": 1})
    out = {r["canopy_id"]: r for r in groups.cluster(rows, CFG["group"])}
    assert all(out[f"pale{i}"]["canopy_group"] == "variegated" for i in range(6))
    assert all(out[f"green{i}"]["canopy_group"] == "non_variegated" for i in range(6))
    assert out["middle"]["canopy_group"] == "unknown" and out["middle"]["group_reason"] == "near_cluster_boundary"
    assert out["few"]["canopy_group"] == "unknown" and out["few"]["group_reason"] == "too_few_leaves"
    assert all(r["group_source"] == "auto_colour_cluster" for r in out.values())


# ---- filter
THR = {"min_predicted_iou": 0.8, "min_stability": 0.9, "min_box_share": 0.001, "max_box_share": 0.6, "min_solidity": 0.85,
       "max_overlap_share": 0.1, "drop_border_touching": True, "drop_crop_edge_touching": True,
       "canopy_max_rejected_share": 0.5, "canopy_min_kept": 1}


def test_merged_two_discs_rejected_by_solidity():
    merged = np.zeros((400, 600), np.uint8)
    cv2.circle(merged, (180, 200), 80, 1, -1)
    cv2.circle(merged, (420, 200), 80, 1, -1)
    cv2.rectangle(merged, (180, 195), (420, 205), 1, -1)  # a thin bridge: two leaves joined at their tips
    merged_poly = masks.mask_to_polygons(merged.astype(bool), 1.0, 0.01)
    single = disc_polygon(300, 330, 30)
    doc = _sam_doc([merged_poly[0], single], [100, 80, 520, 380], [40, 20, 580, 395])
    rows = leaf_filter.measure_photo(doc, (1000, 800), 1.0, leaf_filter.clean_params(CONFIG), CFG["sam"])
    rows = leaf_filter.apply_filter(rows, THR, 1.0, (1000, 800))
    assert rows[0]["verdict"] == "queue" and "solidity" in rows[0]["reasons"]
    assert rows[1]["verdict"] == "keep"


# ---- blackout
def _photo():
    canopies = [{"canopy_id": "p_c01", "box": [10, 10, 90, 90], "train": True, "canopy_group": "variegated"},
                {"canopy_id": "p_c02", "box": [110, 10, 190, 90], "train": True, "canopy_group": "non_variegated"}]
    leaves = {"p_c01": [disc_polygon(50, 50, 20)], "p_c02": [disc_polygon(150, 50, 20)]}
    return canopies, leaves


def test_blackout_group_model_fills_other_group_and_leaves_it_unlabelled():
    canopies, leaves = _photo()
    plan = dataset.plan_photo("foliage_variegated", canopies, leaves, CFG)
    image = np.full((100, 200, 3), 50, np.uint8)
    out = dataset.blackout(image, plan["fill"], plan["keep"], CFG["blackout"]["fill_rgb"], CFG["blackout"]["keep_dilate_px"])
    assert tuple(out[50, 150]) == tuple(CFG["blackout"]["fill_rgb"])   # the non-variegated canopy is filled
    assert tuple(out[50, 50]) == (50, 50, 50)                           # the variegated leaf is untouched
    labelled = [poly for _, poly in plan["labels"]]
    assert all(not (120 < np.mean([p[0] for p in poly]) < 180) for poly in labelled)  # no label in the filled canopy


def test_blackout_combined_fills_nothing():
    canopies, leaves = _photo()
    plan = dataset.plan_photo("foliage_combined", canopies, leaves, CFG)
    assert plan["fill"] == []
    assert sum(cls == 0 for cls, _ in plan["labels"]) == 2


# ---- same folds and leak
def test_same_folds_for_the_three_models():
    photos = [f"ph{i:04d}" for i in range(1, 268)]
    folds = dataset.make_folds(photos, CFG["folds"]["k"], CFG["folds"]["seed"])
    assert folds == dataset.make_folds(list(reversed(photos)), CFG["folds"]["k"], CFG["folds"]["seed"])
    members = {"foliage_variegated": set(photos[:100]), "foliage_non_variegated": set(photos[80:]), "foliage_combined": set(photos)}
    per_model = {m: dataset.subset(folds, s) for m, s in members.items()}
    for model, sub in per_model.items():
        for fold, base in zip(sub, folds):
            assert set(fold["val"]) == set(base["val"]) & members[model]
    assert sorted(p for f in folds for p in f["val"]) == sorted(photos)


def test_leak_check_fails_on_planted_leak():
    folds = dataset.make_folds([f"p{i}" for i in range(20)], 5, 42)
    dataset.check_leak(folds)
    folds[0]["train"].append(folds[0]["val"][0])
    with pytest.raises(dataset.LeakError):
        dataset.check_leak(folds)


# ---- secrets and no Roboflow call
def test_token_scanner_finds_planted_token_and_run_folder_is_clean(tmp_path):
    (tmp_path / "log.md").write_text("x KGAT_abcdefgh1234 y\nrf.e614d24a1b1655755a59375a61122b33.jpg\n", encoding="utf-8")
    hits = checks.scan_tokens(tmp_path)
    assert len(hits) == 1 and hits[0][1].startswith("KGAT_")
    assert checks.scan_tokens(run.run_dir(CFG)) == []


def test_no_roboflow_call_in_the_run_code():
    assert checks.roboflow_calls(PKG) == []


# ---- canopy only
def test_canopy_training_set_contains_only_canopy_boxes(tmp_path, monkeypatch):
    folder = tmp_path / "export"
    (folder / "train").mkdir(parents=True)
    coco = {"categories": [{"id": 0, "name": "old-leaf-shoot"}, {"id": 1, "name": "canopy"}, {"id": 2, "name": "leaf"}, {"id": 3, "name": "pot"}],
            "images": [{"id": 0, "file_name": "IMG_7094_jpg.rf.0123456789abcdef0123456789abcdef.jpg", "width": 100, "height": 200}],
            "annotations": [{"id": 1, "image_id": 0, "category_id": 1, "bbox": [10, 10, 50, 80]},
                            {"id": 2, "image_id": 0, "category_id": 2, "bbox": [20, 20, 10, 10]},
                            {"id": 3, "image_id": 0, "category_id": 3, "bbox": [0, 0, 5, 5]},
                            {"id": 4, "image_id": 0, "category_id": 1, "bbox": [1, 1, 1.5, 4]}]}
    (folder / "train" / "_annotations.coco.json").write_text(json.dumps(coco), encoding="utf-8")
    cfg = json.loads(json.dumps(CFG))
    cfg["canopy"]["v14"]["folder"] = str(folder)
    export = canopy_v14.load(cfg)
    assert export["counts"]["canopy"] == 2 and export["counts"]["canopy_degenerate"] == 1 and export["counts"]["other_classes_dropped"] == 2
    lines = canopy_v14.yolo_lines(export["images"][0])
    assert len(lines) == 1 and all(line.split()[0] == "0" for line in lines)


# ---- matching
def test_roboflow_name_matches_our_photo():
    assert canopy_v14.original_stem("IMG_7094_jpg.rf.e614d24a1b1655755a59375a61122b33.jpg") == "IMG_7094"
    export = {"images": [{"file": "train/IMG_7094_jpg.rf.e614d24a1b1655755a59375a61122b33.jpg", "stem": "IMG_7094"}]}
    rows = canopy_v14.match(export, [{"file_id": "ph0123", "stem": "IMG_7094"}], {}, {}, 20)
    assert rows[0]["file_id"] == "ph0123" and rows[0]["how"] == "file_name_stem"


# ---- fallback
def test_missing_export_gives_fallback_boxes_and_the_run_continues(tmp_path):
    cfg = json.loads(json.dumps(CFG))
    cfg["canopy"]["v14"]["folder"] = str(tmp_path / "missing")
    assert canopy_v14.load(cfg) is None
    photos = [{"file_id": f"ph{i}", "stem": f"S{i}", "key": f"s{i}", "orig_size": [1000, 800]} for i in range(3)]
    fallback = boxes.zero_shot_entries({p["file_id"]: [{"box": [100, 100, 400, 400], "score": 0.5, "phrase": "plant"}] for p in photos})
    built = boxes.build(cfg, photos, {}, fallback)
    assert all(len(v["canopies"]) == 1 and v["canopies"][0]["box_source"] == "zero_shot" and v["fallback_used"] for v in built.values())


def test_priority_and_located_rules():
    step1 = [{"box": [100, 100, 400, 400], "box_source": "our_canopy_model", "score": 0.9}]
    located_far = [{"box": [600, 100, 900, 400], "match_score": 0.99}]
    located_same = [{"box": [110, 105, 395, 410], "match_score": 0.99}]
    out = boxes.merge(step1, [], located_same, (1000, 800), CFG)
    assert [c["box_source"] for c in out["canopies"]] == ["our_canopy_model"] and not out["review_located_mismatch"]
    out = boxes.merge(step1, [], located_far, (1000, 800), CFG)
    assert {c["box_source"] for c in out["canopies"]} == {"our_canopy_model", "located_roboflow"} and out["review_located_mismatch"]
    located_nested = [{"box": [150, 150, 250, 250], "match_score": 0.99}]  # IoU 0.11 but fully inside the step-1 box
    out = boxes.merge(step1, [], located_nested, (1000, 800), CFG)
    assert [c["box_source"] for c in out["canopies"]] == ["our_canopy_model"] and out["review_located_mismatch"]
    assert [c["box_source"] for c in out["review_only"]] == ["located_roboflow"]
    dup = [{"box": [100, 100, 400, 400], "box_source": "human_roboflow_v14", "score": None},
           {"box": [105, 100, 400, 405], "box_source": "our_canopy_model", "score": 0.99}]
    kept, dropped = boxes.clean(dup, (1000, 800), CFG["canopy"]["merge"])
    assert [k["box_source"] for k in kept] == ["human_roboflow_v14"] and dropped[0]["drop_reason"] == "duplicate"


def test_kernel_templates_have_no_secret_and_no_roboflow():
    for path in kernels.KERNEL_DIR.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "KGAT_" not in text and "api_key" not in text.lower() and "roboflow.com" not in text


# ---- leaf box detector (owner direction change 2026-11-24)
def test_leaf_box_merges_leaf_old_shoot_and_keeps_stage(tmp_path):
    from phone_analysis.foliage_draft import leafbox_v14
    folder = tmp_path / "export"
    (folder / "train").mkdir(parents=True)
    coco = {"categories": [{"id": 0, "name": "old-leaf-shoot"}, {"id": 1, "name": "canopy"}, {"id": 2, "name": "leaf"},
                           {"id": 3, "name": "old"}, {"id": 4, "name": "pot"}, {"id": 5, "name": "shoot"}],
            "images": [{"id": 0, "file_name": "IMG_1_jpg.rf.0123456789abcdef0123456789abcdef.jpg", "width": 100, "height": 200}],
            "annotations": [{"id": 1, "image_id": 0, "category_id": 2, "bbox": [10, 10, 20, 20]},
                            {"id": 2, "image_id": 0, "category_id": 3, "bbox": [40, 40, 20, 20]},
                            {"id": 3, "image_id": 0, "category_id": 5, "bbox": [70, 70, 10, 10]},
                            {"id": 4, "image_id": 0, "category_id": 4, "bbox": [0, 0, 50, 50]},
                            {"id": 5, "image_id": 0, "category_id": 1, "bbox": [0, 0, 90, 190]}]}
    (folder / "train" / "_annotations.coco.json").write_text(json.dumps(coco), encoding="utf-8")
    cfg = json.loads(json.dumps(CFG))
    cfg["canopy"]["v14"]["folder"] = str(folder)
    export = canopy_v14.load(cfg)
    got = leafbox_v14.load_leaf_boxes(cfg, export)
    boxes = got["boxes"]["train/" + coco["images"][0]["file_name"]]
    assert [b["stage"] for b in boxes] == ["leaf", "old", "shoot"]
    assert got["counts"] == {"leaf": 1, "old": 1, "shoot": 1, "dropped_pot": 1}
    lines = leafbox_v14.yolo_lines(boxes, 100, 200)
    assert len(lines) == 3 and {line.split()[0] for line in lines} == {"0"}


def test_duplicate_images_share_one_fold():
    from phone_analysis.foliage_draft import leafbox_v14
    h = {f"a{i}": np.random.default_rng(i).random(256) > 0.5 for i in range(10)}
    h["dup"] = h["a3"].copy()
    folds = dataset.make_folds(sorted(h), 5, 42)
    groups = leafbox_v14.duplicate_groups(h, [], 20)
    assert groups == [["a3", "dup"]]
    grouped = leafbox_v14.group_folds(folds, groups)
    fold_of = {n: f["fold"] for f in grouped for n in f["val"]}
    assert fold_of["a3"] == fold_of["dup"]
    dataset.check_leak(grouped)


# ---- leaf instances inside leaf boxes (owner request 2026-11-24)
def test_overlap_pixels_go_to_the_higher_logit_and_counts_match():
    from phone_analysis.foliage_draft import instance_core
    a = np.full((10, 10), -5.0)
    b = np.full((10, 10), -5.0)
    a[2:8, 2:6] = 3.0
    b[2:8, 4:9] = 1.0          # overlaps a on columns 4-5, with a lower logit
    b[2:8, 5] = 4.0            # ... except column 5, where b is higher
    masks_out, own = instance_core.resolve_overlaps([a, b, np.full((10, 10), -1.0)])
    assert len(masks_out) == 3 and own == [24, 30, 0]
    assert masks_out[0][3, 4] and not masks_out[1][3, 4]
    assert masks_out[1][3, 5] and not masks_out[0][3, 5]
    assert not masks_out[2].any()


def test_largest_piece_only_and_negative_points():
    from phone_analysis.foliage_draft import instance_core
    m = np.zeros((20, 20), bool)
    m[1:4, 1:4] = True
    m[8:18, 8:18] = True
    piece, pieces, dropped = instance_core.largest_piece(m)
    assert pieces == 2 and dropped == 9 and piece.sum() == 100
    boxes = [[0, 0, 100, 100], [40, 40, 60, 60], [200, 200, 300, 300]]
    assert instance_core.negative_points(boxes, 0) == [[50.0, 50.0]]
    assert instance_core.negative_points(boxes, 1) == [[50.0, 50.0]]
    assert instance_core.negative_points(boxes, 2) == []


def test_canopy_fallback_and_leaf_owner():
    from phone_analysis.foliage_draft import leaf_instances
    cans = [{"canopy_id": "p_c01", "box": [0, 0, 100, 100]}, {"canopy_id": "p_c02", "box": [50, 0, 300, 100]}]
    assert leaf_instances.owner_canopy([60, 10, 90, 40], cans) == "p_c01"   # both hold the centre; c01 covers more? equal -> first max
    assert leaf_instances.owner_canopy([200, 10, 280, 40], cans) == "p_c02"
    assert leaf_instances.owner_canopy([400, 400, 410, 410], cans) is None


# ---- leaf post v2 (owner request 2026-11-24 evening)
def test_post_v2_pair_features_nested_and_same_leaf():
    from phone_analysis.foliage_draft import leaf_post_v2
    rgb = np.full((400, 400, 3), (60, 140, 60), np.uint8)
    big = [[50, 50], [250, 50], [250, 250], [50, 250]]
    nested = [[120, 120], [160, 120], [160, 160], [120, 160]]          # inside the big square (and carved out of it)
    top = [[300, 20], [380, 20], [380, 100], [300, 100]]
    bottom = [[300, 100], [380, 100], [380, 180], [300, 180]]        # the other half of one leaf, same colour
    leaves = [{"leaf_id": n, "polygons": [p]} for n, p in (("big", big), ("nested", nested), ("top", top), ("bottom", bottom))]
    params = CONFIG["thresholds"]["leaf_colour"]["pixels"]
    rows = {(r["small"], r["big"]): r for r in leaf_post_v2.photo_pairs(rgb, leaves, 1.0, (400, 400), params)}
    assert rows[("nested", "big")]["inside_hull_share"] == 1.0
    pair = rows.get(("top", "bottom")) or rows.get(("bottom", "top"))
    assert pair["union_solidity"] > 0.95 and pair["dE2000"] < 1.0 and pair["shared_boundary_share"] > 0.2
    assert ("top", "big") not in rows and ("big", "top") not in rows   # far apart: no pair


# ---- canopy crops (owner request 2026-11-24 night)
def test_crop_coordinates_round_trip_and_pixels():
    from phone_analysis.foliage_draft import canopy_crops
    size = (400, 300)
    crop, cut = canopy_crops.crop_box([100.4, 50.2, 300.7, 200.9], 0.15, size)
    assert not cut and crop == [70, 27, 331, 224]
    pts = [[100.4, 50.2], [300.7, 200.9], [150.0, 120.5]]
    back = canopy_crops.to_original(canopy_crops.to_crop(pts, crop), crop)
    assert np.allclose(back, pts)
    rgb = np.random.default_rng(0).integers(0, 255, (size[1], size[0], 3), dtype=np.uint8)
    part = rgb[crop[1]:crop[3], crop[0]:crop[2]]
    for x, y in [(70, 27), (200, 100), (330, 223)]:
        u, v = canopy_crops.to_crop([[x, y]], crop)[0]
        assert (part[v, u] == rgb[y, x]).all()
    crop2, cut2 = canopy_crops.crop_box([5, 5, 395, 290], 0.15, size)   # the margin leaves the photo -> clipped and flagged
    assert cut2 and crop2 == [0, 0, 400, 300]
