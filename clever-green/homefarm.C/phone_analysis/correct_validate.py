"""Scores for the reference-free correction (prompt of 2026-11-28, section 5; decision C38). Numbers, no verdict.

  python -m phone_analysis.correct_validate survey      # gains and flags of every manifest photo, all estimators, no image written
  python -m phone_analysis.correct_validate synthetic   # 5.1 known cast / exposure added, then corrected
  python -m phone_analysis.correct_validate board       # 5.2 white of the printed board (scoring only)
  python -m phone_analysis.correct_validate features    # 5.4 plant-state relative features from both sources
  python -m phone_analysis.correct_validate sheet       # 5.5 before / after check sheet
  python -m phone_analysis.correct_validate sheet_compare   # the earlier run's sheet photos: uncorrected | earlier run | this run
  python -m phone_analysis.correct_validate background  # background vs whole-image estimate on the corrected photos (description)

Everything is declared in the config `correction.validation` and in the run's CONTRACT.md before it runs; outputs go
to runs/<run_id>/<validation.out_dir>/ and an existing output is never overwritten. Nothing here writes a corrected
image, changes a parameter, or touches the plant-state run. The board is read ONLY in `board`, only to score.
"""

import csv
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from phone_analysis import colour, common, correct, plant_mask, plant_state, preprocess


# ---------------------------------------------------------------- shared
def _setup(config_path: Path) -> tuple[dict, dict, Path]:
    config = common.load(config_path)
    cfg = correct.block(config)
    correct.declare(config)  # the contract exists and declares these parameters
    out = common.repo_path(config["paths"]["runs_root"]) / cfg["run_id"] / cfg["validation"]["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    return config, cfg, out


def _new(path: Path) -> Path:
    if path.exists():
        raise common.ToolError(common.EXIT_GATE_FAILED, f"would overwrite {path}; a rerun is a new run_id")
    return path


def _write_csv(path: Path, rows: list[dict]) -> None:
    columns = list(dict.fromkeys(c for r in rows for c in r))
    with open(_new(path), "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _read_srgb(path: str) -> np.ndarray:
    """A source photo as the measurement branch sees it (orientation + profile -> sRGB), in memory."""
    with Image.open(path) as image:
        image.load()
        return np.asarray(preprocess.to_srgb(image)[0])


def _manifest(config: dict) -> list[dict]:
    with open(common.repo_path(config["paths"]["sort_manifest_csv"]), encoding="utf-8-sig", newline="") as handle:
        return [r for r in csv.DictReader(handle) if r["class"] != "excluded_video"]


def _map(worker, jobs: list, workers: int) -> list:
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(worker, jobs, chunksize=2))


def _q(values, q) -> float | None:
    values = [v for v in values if v is not None and not np.isnan(v)]
    return float(np.percentile(values, q)) if values else None


def linear_to_lab(linear: np.ndarray) -> np.ndarray:
    """Linear RGB (..., 3), not clipped -> CIE L*a*b* (D65), the same matrix and white as `colour.srgb_to_lab`."""
    xyz = np.asarray(linear, np.float64) @ colour.SRGB_TO_XYZ.T / colour.WHITE_D65
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def delta_e2000_pairs(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """CIEDE2000 between rows of two N x 3 arrays (Sharma, Wu and Dalal 2005; kL = kC = kH = 1); `colour.delta_e2000` row by row."""
    l1, a1, b1 = lab1[:, 0], lab1[:, 1], lab1[:, 2]
    l2, a2, b2 = lab2[:, 0], lab2[:, 1], lab2[:, 2]
    c_bar = (np.hypot(a1, b1) + np.hypot(a2, b2)) / 2
    g = 0.5 * (1 - np.sqrt(c_bar ** 7 / (c_bar ** 7 + 25.0 ** 7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.where(c1p > 0, np.degrees(np.arctan2(b1, a1p)) % 360, 0.0)
    h2p = np.where(c2p > 0, np.degrees(np.arctan2(b2, a2p)) % 360, 0.0)
    grey = c1p * c2p == 0
    dh = h2p - h1p
    dh = np.where(grey, 0.0, np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh)))
    dh_big = 2 * np.sqrt(c1p * c2p) * np.sin(np.radians(dh / 2))
    l_bar, c_bar_p = (l1 + l2) / 2, (c1p + c2p) / 2
    total = h1p + h2p
    h_bar = np.where(grey, total, np.where(np.abs(h1p - h2p) <= 180, total / 2, np.where(total < 360, (total + 360) / 2, (total - 360) / 2)))
    t = (1 - 0.17 * np.cos(np.radians(h_bar - 30)) + 0.24 * np.cos(np.radians(2 * h_bar))
         + 0.32 * np.cos(np.radians(3 * h_bar + 6)) - 0.20 * np.cos(np.radians(4 * h_bar - 63)))
    r_c = 2 * np.sqrt(c_bar_p ** 7 / (c_bar_p ** 7 + 25.0 ** 7))
    s_l = 1 + 0.015 * (l_bar - 50) ** 2 / np.sqrt(20 + (l_bar - 50) ** 2)
    s_c, s_h = 1 + 0.045 * c_bar_p, 1 + 0.015 * c_bar_p * t
    r_t = -np.sin(np.radians(60 * np.exp(-((h_bar - 275) / 25) ** 2))) * r_c
    dl, dc = l2 - l1, c2p - c1p
    return np.sqrt((dl / s_l) ** 2 + (dc / s_c) ** 2 + (dh_big / s_h) ** 2 + r_t * (dc / s_c) * (dh_big / s_h))


def spearman(a, b) -> float | None:
    """Rank correlation with average ranks for ties; None with fewer than 3 pairs or no spread."""
    pairs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None and not np.isnan(x) and not np.isnan(y)]
    if len(pairs) < 3:
        return None

    def rank(values):
        _, inverse, counts = np.unique(values, return_inverse=True, return_counts=True)
        return (np.cumsum(counts) - (counts - 1) / 2)[inverse]

    ra, rb = rank(np.array([p[0] for p in pairs])), rank(np.array([p[1] for p in pairs]))
    if ra.std() == 0 or rb.std() == 0:
        return None
    return float(np.corrcoef(ra, rb)[0, 1])


def _sample_photos(cfg: dict) -> list[str]:
    sample = json.loads(common.repo_path(cfg["validation"]["sample"]).read_text(encoding="utf-8"))
    return sorted({c["photo_id"] for c in sample["canopies"]})


# ---------------------------------------------------------------- survey: every photo, every estimator, no file
def _survey_one(job) -> list[dict]:
    cfg, row, boxes, names = job
    rgb = _read_srgb(row["path"])
    out = []
    for name in names:
        m = correct.estimate(rgb, cfg, boxes, name)
        out.append({"file_id": row["file_id"], "source": row["source"], "class": row["class"], "estimator": name, "pixel_set": m["pixel_set"],
                    "pixel_share": round(m["pixel_share"], 4), "wb_gain_r": m["wb_gains"][0], "wb_gain_b": m["wb_gains"][2],
                    "luminance_median_before": m["luminance_median_before"], "exposure_gain": m["exposure_gain"],
                    "new_clipped_share": m["new_clipped_share"], "flags": ";".join(m["flags"])})
    return out


def survey(config_path: Path) -> dict:
    config, cfg, out = _setup(config_path)
    _new(out / "survey.csv")
    boxes = correct.canopy_boxes(config, cfg["manifest_session"])
    names = cfg["validation"]["estimators"]
    rows = [r for part in _map(_survey_one, [(cfg, r, boxes.get(r["file_id"]), names) for r in _manifest(config)], cfg["validation"]["workers"]) for r in part]
    _write_csv(out / "survey.csv", rows)
    table = defaultdict(lambda: defaultdict(list))
    for r in rows:
        table[r["estimator"]][r["source"]].append(r)
        table[r["estimator"]]["ALL"].append(r)
    summary = {}
    for name, by_source in table.items():
        summary[name] = {}
        for source, items in sorted(by_source.items()):
            flags = Counter(f for r in items for f in r["flags"].split(";") if f)
            summary[name][source] = {"photos": len(items), "flags": dict(sorted(flags.items())),
                                     **{f"{k}_{tag}": _q([r[k] for r in items], q) for k in ("wb_gain_r", "wb_gain_b", "exposure_gain")
                                        for tag, q in (("min", 0), ("p05", 5), ("med", 50), ("p95", 95), ("max", 100))}}
    common.write_json(_new(out / "survey_summary.json"), summary)
    return {"photos": len(rows) // len(names), "estimators": names, "csv": str(out / "survey.csv")}


# ---------------------------------------------------------------- 5.1 synthetic cast and exposure
def _plant_pixels(shape, items, limit: int) -> np.ndarray:
    """Flat indices of the approved plant-mask pixels of one photo (at most `limit`, evenly spaced)."""
    plant = np.zeros(shape, bool)
    for answer, proposal in items:
        mask = plant_mask.resolve(answer, proposal)
        x1, y1, x2, y2 = proposal["crop"]
        plant[y1:y2, x1:x2] |= mask
    index = np.flatnonzero(plant)
    return index[::max(1, int(np.ceil(len(index) / limit)))]


def _synthetic_one(job) -> list[dict]:
    cfg, file_id, path, boxes, items = job
    sc, names = cfg["validation"]["synthetic"], cfg["validation"]["estimators"]
    rgb = _read_srgb(path)
    index = _plant_pixels(rgb.shape[:2], items, sc["max_plant_px"])
    base_px = rgb.reshape(-1, 3)[index]
    base_lab = {name: colour.srgb_to_lab(correct.apply_gains(base_px, correct.estimate(rgb, cfg, boxes, name)["total_gains"])) for name in names}
    plain_lab = colour.srgb_to_lab(base_px)
    changes = [("cast", f"R{r:g}_B{b:g}", [r, 1.0, b]) for r, b in sc["casts_rb"]] + [("exposure", f"x{e:g}", [e, e, e]) for e in sc["exposures"]]
    rows = []
    for kind, label, gains in changes:
        altered = correct.apply_gains(rgb, gains)
        px = altered.reshape(-1, 3)[index]

        def row(name, lab_a, lab_b, flags=""):
            d = delta_e2000_pairs(lab_a, lab_b)
            return {"file_id": file_id, "kind": kind, "alteration": label, "estimator": name, "plant_px": len(index),
                    "dE_med": float(np.median(d)), "dE_p95": float(np.percentile(d, 95)), "flags_altered": flags}

        rows.append(row("uncorrected", plain_lab, colour.srgb_to_lab(px)))
        for name in names:
            m = correct.estimate(altered, cfg, boxes, name)
            rows.append(row(name, base_lab[name], colour.srgb_to_lab(correct.apply_gains(px, m["total_gains"])), ";".join(m["flags"])))
    return rows


def synthetic(config_path: Path) -> dict:
    config, cfg, out = _setup(config_path)
    _new(out / "synthetic.csv")
    ps = plant_mask.load()
    answers = plant_mask.read_answers(common.REPO_ROOT / ps["page"]["mask_human_dir"], "plant_mask")
    sources, boxes = correct.photo_sources(config, cfg["manifest_session"]), correct.canopy_boxes(config, cfg["manifest_session"])
    per_photo = defaultdict(list)
    for crop_id, answer in sorted(answers.items()):
        if answer["verdict"] != "rejected":
            proposal = plant_mask._json(common.REPO_ROOT / ps["plant_mask"]["out_dir"] / f"{crop_id}.json")
            per_photo[proposal["photo_id"]].append((answer, proposal))
    photos = [p for p in _sample_photos(cfg) if p in per_photo]
    rows = [r for part in _map(_synthetic_one, [(cfg, p, str(sources[p]), boxes.get(p), per_photo[p]) for p in photos], cfg["validation"]["workers"]) for r in part]
    _write_csv(out / "synthetic.csv", rows)
    summary = {"photos": len(photos), "photos_in_sample": len(_sample_photos(cfg)), "approved_masks": sum(len(per_photo[p]) for p in photos),
               "note": "per photo the median and p95 of the per-pixel CIEDE2000 between the corrected original and the corrected altered copy; "
                       "below: the median over photos of those two numbers. The alteration and the correction are the same model (a global gain), "
                       "so this check flatters the correction.", "by_kind": {}, "by_alteration": {}}
    for key, group in (("by_kind", lambda r: r["kind"]), ("by_alteration", lambda r: r["alteration"])):
        cells = defaultdict(list)
        for r in rows:
            cells[(group(r), r["estimator"])].append(r)
        for (g, name), items in cells.items():
            summary[key].setdefault(g, {})[name] = {"n": len(items), "dE_med_median": _q([r["dE_med"] for r in items], 50),
                                                    "dE_med_p95": _q([r["dE_med"] for r in items], 95), "dE_p95_median": _q([r["dE_p95"] for r in items], 50)}
    common.write_json(_new(out / "synthetic_summary.json"), summary)
    return {"photos": len(photos), "rows": len(rows), "csv": str(out / "synthetic.csv")}


# ---------------------------------------------------------------- 5.2 the printed board's white (scoring only)
def white_rings(rgb: np.ndarray, bc: dict) -> list[np.ndarray]:
    """Pixel sets (N x 3 uint8) of the white margin around each detected marker."""
    scale = min(1.0, bc["detect_long_side_px"] / max(rgb.shape[:2]))
    grey = cv2.cvtColor(cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else rgb, cv2.COLOR_RGB2GRAY)
    detector = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, bc["aruco_dict"])), cv2.aruco.DetectorParameters())
    corners, ids, _ = detector.detectMarkers(grey)
    unit = np.array([[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]], np.float32)
    out = []
    for quad in corners if ids is not None else []:
        h = cv2.getPerspectiveTransform(unit, (quad[0] / scale).astype(np.float32))
        outer, inner = (cv2.perspectiveTransform((unit * k)[None], h)[0] for k in (bc["ring_outer"], bc["ring_inner"]))
        x1, y1 = np.floor(outer.min(axis=0)).astype(int)
        x2, y2 = np.ceil(outer.max(axis=0)).astype(int)
        if x1 < 0 or y1 < 0 or x2 > rgb.shape[1] or y2 > rgb.shape[0]:
            continue
        canvas = np.zeros((y2 - y1, x2 - x1), np.uint8)
        cv2.fillPoly(canvas, [np.round(outer - [x1, y1]).astype(np.int32)], 1)
        cv2.fillPoly(canvas, [np.round(inner - [x1, y1]).astype(np.int32)], 0)
        out.append(rgb[y1:y2, x1:x2][canvas.astype(bool)])
    return out


def _board_one(job) -> list[dict]:
    cfg, row = job
    bc, names = cfg["validation"]["board"], cfg["validation"]["estimators"]
    rgb = _read_srgb(row["path"])
    rings = [r[(r < cfg["pixels"]["clip_high"]).all(axis=1)] for r in white_rings(rgb, bc)]
    rings = [correct.LINEAR_OF_8BIT[r] for r in rings if len(r) >= bc["min_ring_px"]]
    base = {"file_id": row["file_id"], "source": row["source"], "markers": len(rings)}
    if len(rings) < bc["min_markers"]:
        return [{**base, "estimator": "uncorrected", "scored": False}]
    out = []
    for name in ["uncorrected", *names]:
        m = None if name == "uncorrected" else correct.estimate(rgb, cfg, None, name)
        gains = np.ones(3) if m is None else np.array(m["total_gains"])
        lab = np.median([np.median(linear_to_lab(r * gains), axis=0) for r in rings], axis=0)     # not clipped: the gains act on linear values
        mean = np.median([r.mean(axis=0) * gains for r in rings], axis=0)
        out.append({**base, "estimator": name, "scored": True, "L": float(lab[0]), "a": float(lab[1]), "b": float(lab[2]),
                    "chroma": float(np.hypot(lab[1], lab[2])), "r_over_g": float(mean[0] / mean[1]), "b_over_g": float(mean[2] / mean[1]),
                    "flags": "" if m is None else ";".join(m["flags"])})
    return out


def board(config_path: Path) -> dict:
    config, cfg, out = _setup(config_path)
    _new(out / "board.csv")
    bc = cfg["validation"]["board"]
    photos = [r for r in _manifest(config) if r["source"] in bc["sources"]]
    rows = [r for part in _map(_board_one, [(cfg, r) for r in photos], cfg["validation"]["workers"]) for r in part]
    _write_csv(out / "board.csv", rows)
    scored = [r for r in rows if r["scored"]]
    summary = {"photos": len(photos), "photos_scored": len({r["file_id"] for r in scored}),
               "note": "white margin of the markers; per photo the median over markers; after-values from linear RGB x the total gains (not clipped). "
                       "The paper white is assumed neutral. These photos have no canopy boxes: background_* estimators = their whole-image estimate here.",
               "ALL": {}, "by_source": {}}

    def cell(items):
        a, b = np.array([r["a"] for r in items]), np.array([r["b"] for r in items])
        return {"n": len(items), "abs_a_med": float(np.median(np.abs(a))), "abs_b_med": float(np.median(np.abs(b))), "a_med": float(np.median(a)),
                "b_med": float(np.median(b)), "a_std": float(a.std()), "b_std": float(b.std()), "chroma_med": _q([r["chroma"] for r in items], 50),
                "chroma_p95": _q([r["chroma"] for r in items], 95), "L_med": _q([r["L"] for r in items], 50), "L_std": float(np.std([r["L"] for r in items])),
                "r_over_g_med": _q([r["r_over_g"] for r in items], 50), "b_over_g_med": _q([r["b_over_g"] for r in items], 50),
                "b_over_g_std": float(np.std([r["b_over_g"] for r in items])), "r_over_g_std": float(np.std([r["r_over_g"] for r in items]))}

    for name in ["uncorrected", *cfg["validation"]["estimators"]]:
        items = [r for r in scored if r["estimator"] == name]
        summary["ALL"][name] = cell(items)
        for source in bc["sources"]:
            part = [r for r in items if r["source"] == source]
            if part:
                summary["by_source"].setdefault(source, {})[name] = cell(part)
    common.write_json(_new(out / "board_summary.json"), summary)
    return {"photos": len(photos), "scored": summary["photos_scored"], "csv": str(out / "board.csv")}


# ---------------------------------------------------------------- 5.4 plant-state relative features, both sources
COMPARE = ("ref_L", "ref_a", "ref_b", "dE_p50", "dE_p95", "dL_iqr", "da_iqr", "db_iqr", "pattern_share",
           "offcolour_share_k5", "offcolour_share_k10", "offcolour_share_k15", "offcolour_share_k20",
           "toward_yellow_k10", "toward_brown_k10", "toward_pale_k10", "toward_dark_k10",
           "leaf_med_k10", "leaf_max_k10", "leafref_dE_med", "leafref_dE_max")


def features(config_path: Path) -> dict:
    config, cfg, out = _setup(config_path)
    session = cfg["manifest_session"]
    ps = plant_mask.load()
    answers = plant_mask.read_answers(common.REPO_ROOT / ps["page"]["mask_human_dir"], "plant_mask")
    leaf_boxes, result = {}, {}
    for unit in cfg["validation"]["features"]["units"]:
        _new(out / f"plant_state_compare_{unit}.csv")
        fc, pixels, variegation, sha = plant_state._settings(ps, unit)
        rows = []
        for crop_id, answer, info, proposal, mask, rgb in plant_state._plants(ps, answers):
            fid = info["photo_id"]
            meta = json.loads(correct.metadata_json(config, session, fid).read_text(encoding="utf-8"))
            images = ((correct.UNCORRECTED, rgb), (correct.COLOUR_LEVEL, correct.apply_gains(rgb, meta["total_gains"])))
            for level, image in images:
                if unit == "features":
                    if fid not in leaf_boxes:
                        leaf_boxes[fid] = {leaf["leaf_id"]: leaf["box"] for leaf in plant_mask._json(common.REPO_ROOT / ps["sources"]["leaf_masks_dir"] / f"{fid}.json")["leaves"]}
                    x0, y0 = proposal["crop"][:2]
                    ids = [p["leaf_id"] for p in proposal["parts"] if p["leaf_id"] not in set(answer.get("removed_parts", []))] + [m["leaf_id"] for m in answer.get("merged_parts", [])]
                    values, _ = plant_state.measure(image, mask, info["group"], fc, pixels, variegation,
                                                    [[b[0] - x0, b[1] - y0, b[2] - x0, b[3] - y0] for b in (leaf_boxes[fid][i] for i in ids)])
                else:
                    leaves, subtracted = plant_state.plant_leaves(answer, proposal)
                    label = plant_state.leaf_label_map((mask.shape[1], mask.shape[0]), leaves, subtracted)
                    values, _, _ = plant_state.measure_leaves(image, label, leaves, info["group"], fc, pixels, variegation)
                rows.append({"crop_id": crop_id, "photo_id": fid, "group": info["group"], "colour_level": level, "image_source": "crop PNG" if level == correct.UNCORRECTED else "crop PNG x total gains of the photo",
                             "plant_state_params_sha256": sha, "correction_params_sha256": meta["params_sha256"],
                             **{k: v for k, v in values.items() if not k.startswith("hist_")}})
        _write_csv(out / f"plant_state_compare_{unit}.csv", rows)
        plain = {r["crop_id"]: r for r in rows if r["colour_level"] == correct.UNCORRECTED}
        fixed = {r["crop_id"]: r for r in rows if r["colour_level"] == correct.COLOUR_LEVEL}
        with open(common.REPO_ROOT / fc["out_csv"], encoding="utf-8", newline="") as handle:
            stored = {r["crop_id"]: r for r in csv.DictReader(handle)}
        worst = 0.0
        for crop_id, r in plain.items():
            for k in COMPARE:
                if r.get(k) is not None and stored.get(crop_id, {}).get(k) not in (None, ""):
                    worst = max(worst, abs(float(stored[crop_id][k]) - float(r[k])))
        table = {}
        for k in COMPARE:
            pairs = [(plain[c][k], fixed[c][k]) for c in plain if plain[c].get(k) is not None and fixed[c].get(k) is not None]
            if pairs:
                diff = np.array([b - a for a, b in pairs])
                table[k] = {"n": len(pairs), "uncorrected_med": float(np.median([a for a, _ in pairs])), "corrected_med": float(np.median([b for _, b in pairs])),
                            "diff_med": float(np.median(diff)), "abs_diff_med": float(np.median(np.abs(diff))), "abs_diff_p95": float(np.percentile(np.abs(diff), 95)),
                            "abs_diff_max": float(np.abs(diff).max()), "spearman": spearman([a for a, _ in pairs], [b for _, b in pairs])}
        result[unit] = {"plants": len(plain), "stored_table": fc["out_csv"], "max_abs_diff_uncorrected_vs_stored_table": worst, "values": table}
    common.write_json(_new(out / "plant_state_compare_summary.json"), result)
    return {u: {"plants": v["plants"], "recomputed_vs_stored_max_abs_diff": v["max_abs_diff_uncorrected_vs_stored_table"]} for u, v in result.items()}


# ---------------------------------------------------------------- 5.5 check sheet
def sheet(config_path: Path) -> dict:
    config, cfg, out = _setup(config_path)
    sc, session = cfg["validation"]["sheet"], cfg["manifest_session"]
    _new(out / "check_sheet.jpg")
    with open(common.repo_path(config["paths"]["photo_correction_csv"]), encoding="utf-8", newline="") as handle:
        rows = [r for r in csv.DictReader(handle) if r["run_id"] == cfg["run_id"] and r["params_sha256"] == correct.params_sha256(cfg)]
    size = lambda r: max(abs(np.log2(float(r[f"total_gain_{c}"]))) for c in "rgb")
    rows.sort(key=lambda r: (-size(r), r["photo_id"]))
    chosen = rows[:sc["pairs"]]
    side, pad, text = sc["tile_long_side_px"], 8, 34
    canvas = Image.new("RGB", (2 * (2 * side + 3 * pad), int(np.ceil(len(chosen) / 2)) * (side + text + pad) + pad), (30, 30, 30))
    draw = ImageDraw.Draw(canvas)
    for i, r in enumerate(chosen):
        x0, y0 = (i % 2) * (2 * side + 3 * pad) + pad, (i // 2) * (side + text + pad) + pad
        for j, source in enumerate(("srgb", "corrected")):
            tile = Image.fromarray(correct.load(session, r["photo_id"], source, config)[0])
            tile.thumbnail((side, side))
            canvas.paste(tile, (x0 + j * (side + pad), y0 + text))
        draw.text((x0, y0), f"{r['photo_id']}  left: uncorrected  right: {correct.COLOUR_LEVEL}", fill=(255, 255, 255))
        draw.text((x0, y0 + 14), f"gains R {float(r['total_gain_r']):.2f} G {float(r['total_gain_g']):.2f} B {float(r['total_gain_b']):.2f}  "
                                 f"exposure {float(r['exposure_gain']):.2f}  {r['pixel_set']}  {r['flags']}", fill=(255, 220, 120))
    canvas.save(out / "check_sheet.jpg", quality=90)
    listing = [{"photo_id": r["photo_id"], "max_abs_log2_gain": round(size(r), 3), **{k: r[k] for k in ("total_gain_r", "total_gain_g", "total_gain_b", "wb_gain_r", "wb_gain_b",
                                                                                                    "exposure_gain", "pixel_set", "flags", "new_clipped_share")}} for r in rows]
    common.write_json(_new(out / "largest_gains.json"), {"files": len(rows), "on_sheet": [r["photo_id"] for r in chosen], "by_size": listing})
    return {"files": len(rows), "on_sheet": len(chosen), "sheet": str(out / "check_sheet.jpg")}


def sheet_compare(config_path: Path) -> dict:
    """The same photos as an earlier run's sheet: uncorrected | earlier run | this run (owner, C38 K1 answer 2)."""
    config, cfg, out = _setup(config_path)
    sc, session = cfg["validation"]["sheet"], cfg["manifest_session"]
    other = sc["compare"]
    _new(out / "check_sheet_compare.jpg")
    runs = common.repo_path(config["paths"]["runs_root"])
    photos = json.loads((runs / other["run_id"] / cfg["validation"]["out_dir"] / "largest_gains.json").read_text(encoding="utf-8"))["on_sheet"][:sc["pairs"]]
    side, pad, text = sc["tile_long_side_px"], 8, 48
    width = 3 * side + 4 * pad
    canvas = Image.new("RGB", (2 * width, int(np.ceil(len(photos) / 2)) * (side + text + pad) + pad), (30, 30, 30))
    draw = ImageDraw.Draw(canvas)
    for i, photo in enumerate(photos):
        x0, y0 = (i % 2) * width + pad, (i // 2) * (side + text + pad) + pad
        old_png = correct.work_root(config) / session / other["corrected_dir"] / f"{correct.stem_of(photo)}.png"
        old = json.loads(old_png.with_suffix(".correction.json").read_text(encoding="utf-8"))
        new = correct.load(session, photo, "corrected", config)[1]["metadata"]
        tiles = (correct.load(session, photo, "srgb", config)[0], preprocess.read_rgb(old_png), correct.load(session, photo, "corrected", config)[0])
        for j, rgb in enumerate(tiles):
            tile = Image.fromarray(rgb)
            tile.thumbnail((side, side))
            canvas.paste(tile, (x0 + j * (side + pad), y0 + text))
        gains = lambda m: "R {:.2f} G {:.2f} B {:.2f}".format(*m["total_gains"])
        draw.text((x0, y0), f"{photo}   uncorrected | {other['run_id']} ({old['estimator']}) | {cfg['run_id']} ({new['estimator']})", fill=(255, 255, 255))
        draw.text((x0, y0 + 14), f"v1 gains {gains(old)}  {';'.join(old['flags'])}", fill=(255, 220, 120))
        draw.text((x0, y0 + 28), f"v2 gains {gains(new)}  {';'.join(new['flags'])}", fill=(150, 220, 255))
    canvas.save(out / "check_sheet_compare.jpg", quality=90)
    return {"photos": len(photos), "sheet": str(out / "check_sheet_compare.jpg")}


def _background_one(job) -> list[dict]:
    cfg, file_id, path, boxes, pairs = job
    rgb = _read_srgb(path)
    rows = []
    for back, whole in pairs:
        b, w = correct.estimate(rgb, cfg, boxes, back), correct.estimate(rgb, cfg, boxes, whole)
        rows.append({"file_id": file_id, "background_estimator": back, "whole_estimator": whole, "pixel_set": b["pixel_set"],
                     "background_share": round(b["pixel_share"], 4), "flags_background": ";".join(b["flags"]),
                     "wb_r_background": b["wb_gains"][0], "wb_r_whole": w["wb_gains"][0], "wb_b_background": b["wb_gains"][2], "wb_b_whole": w["wb_gains"][2],
                     "exposure_background": b["exposure_gain"], "exposure_whole": w["exposure_gain"],
                     "log2_r_diff": float(np.log2(b["wb_gains"][0] / w["wb_gains"][0])), "log2_b_diff": float(np.log2(b["wb_gains"][2] / w["wb_gains"][2])),
                     "log2_exposure_diff": float(np.log2(b["exposure_gain"] / w["exposure_gain"]))})
    return rows


def background(config_path: Path) -> dict:
    """Background estimate next to its whole-image twin on the corrected photos (a description, not a score)."""
    config, cfg, out = _setup(config_path)
    _new(out / "background_vs_whole.csv")
    bc, session = cfg["validation"]["background"], cfg["manifest_session"]
    photos = json.loads(common.repo_path(cfg["validation"]["photos"]).read_text(encoding="utf-8"))
    sources, boxes = correct.photo_sources(config, session), correct.canopy_boxes(config, session)
    rows = [r for part in _map(_background_one, [(cfg, p, str(sources[p]), boxes.get(p), bc["pairs"]) for p in photos], cfg["validation"]["workers"]) for r in part]
    _write_csv(out / "background_vs_whole.csv", rows)
    summary = {"photos": len(photos), "note": "log2 diff = log2(background gain / whole-image gain); +1 = twice the gain. Leaves vote in the whole-image estimate only.", "pairs": {}}
    for back, whole in bc["pairs"]:
        items = [r for r in rows if r["background_estimator"] == back and r["pixel_set"] == "background"]
        cell = {"photos_with_background": len(items), "fallback": sum(r["background_estimator"] == back and r["pixel_set"] != "background" for r in rows)}
        for k in ("wb_r_background", "wb_r_whole", "wb_b_background", "wb_b_whole", "log2_r_diff", "log2_b_diff", "log2_exposure_diff"):
            cell[k] = {tag: _q([r[k] for r in items], q) for tag, q in (("min", 0), ("p05", 5), ("med", 50), ("p95", 95), ("max", 100))}
        cell["abs_log2_b_diff_over_0.25"] = sum(abs(r["log2_b_diff"]) > 0.25 for r in items)
        cell["abs_log2_r_diff_over_0.25"] = sum(abs(r["log2_r_diff"]) > 0.25 for r in items)
        summary["pairs"][f"{back} vs {whole}"] = cell
    common.write_json(_new(out / "background_vs_whole_summary.json"), summary)
    return {"photos": len(photos), "rows": len(rows)}


STEPS = {"survey": survey, "synthetic": synthetic, "board": board, "features": features, "sheet": sheet, "sheet_compare": sheet_compare,
         "background": background}


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser("correct_validate", "Scores for the reference-free correction (numbers, no verdict).")
    parser.add_argument("step", choices=sorted(STEPS))
    return common.run_cli("correct_validate", parser, lambda args: (common.EXIT_OK, {"step": args.step, **STEPS[args.step](args.config)}), argv)


if __name__ == "__main__":
    sys.exit(main())
