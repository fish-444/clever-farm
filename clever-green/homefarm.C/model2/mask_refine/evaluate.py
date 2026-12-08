"""PC step: proxy measures of the in-box leaf-mask refinement for SINGLE-PLANT state analysis (CLI prompt rev 2,
2026-12-07). Re-uses the Kaggle masks of hfc-inbox-refine-261207 (all 175 v14 images, L and C boxes, every candidate
prompt); only the single-plant photos are scored here.

Single-plant photo = a v14 image with exactly one human canopy box (49 of 175). Boxes = held-out v14 fold models.
Step 4 (hole fill) and step 5 (overlap rule) run here; score / depth rules reuse phone_analysis.leaf_deviation.
State values reuse leaf_deviation.measure (v2.1) + plant_state.delta_e2000_to, the same path as model2/raw_extract.

  --phase reduced   steps 1 / 12 / 123 / 1234 x overlap rule, band (0.3, 0.7), k 4, both negative-point variants
  --phase sweep --sweep-steps 123,1234   every (band, k) for those step combinations x overlap rule
  --render ID,ID    check_*.jpg (baseline vs the two settings) + <photo_id>.refine.json for baseline and them

All values are PROXIES (no human mask exists).
"""

import argparse
import csv
import gzip
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(HERE), str(REPO), str(REPO / "runs/261203_leaf_stage_v1")]
import refine as rf  # noqa: E402
from p2_score import match  # noqa: E402
from phone_analysis import colour, leaf_deviation as ld, plant_state  # noqa: E402

RUN = Path(os.environ.get("REFINE_RUN", str(REPO / "model2/runs/261207_inbox_refine")))
RAW = Path(os.environ.get("REFINE_RAW", "C:/homefarm_data/homefarm_c_work/inbox_refine/k_out/out"))
CRF_RAW = Path(os.environ.get("REFINE_CRF_RAW", "C:/homefarm_data/homefarm_c_work/inbox_refine/crf_out/out"))
JOB = REPO / "model2/runs/261207_inbox_refine/kaggle/ds_job/job.json"
DS = REPO / "runs/261123_foliage_leafseg_auto_draft/kaggle"
CFG = json.load(open(HERE / "refine_config.json", encoding="utf-8"))
HOLE = int(CFG["hole_fill_max_px"]["value"])
EDGE_PX = int(CFG["photo_edge_px"])
DEPTH_PARAMS = {k: v for k, v in CFG["depth_rule_params"].items() if not k.startswith("_")}
PARAMS = ld.load_params()
MIN_SOL = float(PARAMS["mask_min_solidity"]["value"])
RULES = CFG["candidates"]["overlap_rule"]
BASELINE = "s1|-|-|-|score"
VALUES = ["area_px", "perimeter_px", "edge_de2000_mean", "centre_de2000_mean", "abnormal", "yellow", "brown", "pale",
          "pattern_or_sheen", "shade_or_dark"]


# ---------------------------------------------------------------- settings
def sid(steps, neg, band, k, rule):
    if steps == "1":
        return f"s1|-|-|-|{rule}"
    if steps == "12":
        return f"s12|{neg}|-|-|{rule}"
    return f"s{steps}|{neg}|{band[0]}-{band[1]}|{k}|{rule}"


def parse(s):
    steps, neg, band, k, rule, *crf = s.split("|")                 # optional 6th field "crf:P1" (CLI addendum 2026-12-08)
    return {"steps": steps[1:], "neg": neg, "band": tuple(float(x) for x in band.split("-")) if band != "-" else None,
            "k": int(k) if k != "-" else None, "rule": rule, "crf": crf[0].split(":")[1] if crf else None}


def mask_key(p):
    if p.get("crf"):                                               # CRF masks: step-1 source or the best step-1-2-3 source
        return ("crf", f"{'s1' if p['steps'] == '1' else 'best'}|{p['crf']}")
    if p["steps"] == "1":
        return ("s1",)
    if p["steps"] == "12":
        return ("s12", p["neg"])
    return ("s123", f"{p['neg']}|{p['band'][0]}-{p['band'][1]}|{p['k']}")


def settings(phase, sweep_steps, sweep_neg=None):
    out, red = [], CFG["reduced_grid"]
    if phase == "crf":
        for rule in RULES:
            for steps in ("1", "1234"):
                for pk in CFG["crf"]["params"]:
                    out.append(sid(steps, red["neg"], red["band"], red["k"], rule) + f"|crf:{pk}")
    elif phase == "reduced":
        for rule in RULES:
            out.append(sid("1", None, None, None, rule))
            for steps in ("12", "123", "1234"):
                for neg in CFG["candidates"]["neg"]:
                    out.append(sid(steps, neg, red["band"], red["k"], rule))
    else:
        for steps in sweep_steps:
            for neg in sweep_neg or CFG["candidates"]["neg"]:
                for band in CFG["candidates"]["band"]:
                    for k in CFG["candidates"]["k"]:
                        for rule in RULES:
                            out.append(sid(steps, neg, band, k, rule))
    return out


# ---------------------------------------------------------------- data
def human_boxes(name, W, H):
    attrs = json.load(open(DS / "ds_leafbox/leafbox_attributes.json", encoding="utf-8"))["stage"]
    out = {}
    for typ, folder in (("L", "ds_leafbox"), ("C", "ds_canopy")):
        rows = []
        for ln in (DS / folder / f"{name}.txt").read_text(encoding="utf-8").splitlines():
            if ln.strip():
                _, x, y, w, h = map(float, ln.split()[:5])
                rows.append({"box": [(x - w / 2) * W, (y - h / 2) * H, (x + w / 2) * W, (y + h / 2) * H]})
        if typ == "L":
            for r, st in zip(rows, attrs.get(name, [])):
                r["stage"] = st
        out[typ] = rows
    return out


def single_plant(job):
    """v14 images with exactly one human canopy box."""
    return [im for im in job["images"]
            if sum(1 for ln in (DS / "ds_canopy" / f"{im['name']}.txt").read_text(encoding="utf-8").splitlines() if ln.strip()) == 1]


def variegated_names(job):
    """Photo-level variegated flag of the existing auto split (ds_foliage_variegated; a proposal, not a human label)."""
    stem_key = {r["roboflow_file"].split("/")[-1].split("_jpg.rf.")[0]: r["key"]
                for r in csv.DictReader(open(REPO / "runs/261203_canopy_v2/r0_photo_list.csv", encoding="utf-8-sig")) if r["roboflow_file"]}
    var = {p.stem for p in (DS / "ds_foliage_variegated").glob("*.jpg")}
    return {im["name"] for im in job["images"] if stem_key.get(im["name"].split("_", 1)[1]) in var}


def records(names):
    with gzip.open(RAW / "masks.jsonl.gz", "rt", encoding="utf-8") as f:
        for ln in f:
            if ln.split('"name": "', 1)[1].split('"', 1)[0] in names:
                yield json.loads(ln)


def box_area(b):
    return (b[2] - b[0]) * (b[3] - b[1])


# ---------------------------------------------------------------- masks of one setting
def final_masks(rec_boxes, boxes, p, H, W, depth, scores, cache):
    """-> (masks before step 5, masks after, seconds for steps 4 + 5)."""
    key = mask_key(p)
    if key not in cache:
        cache[key] = [rf.unrle(r[key[0]] if len(key) == 1 else r[key[0]][key[1]], H, W) for r in rec_boxes]
    pre = cache[key]
    t = time.perf_counter()
    if "4" in p["steps"]:
        pre = [rf.fill_small_holes(m, rf.box_bounds(b, H, W), HOLE) for m, b in zip(pre, boxes)]
    post = rf.resolve(p["rule"], [m.copy() for m in pre], scores, depth, DEPTH_PARAMS) if pre else []
    return pre, post, time.perf_counter() - t


def gpu_seconds(rec, p, typ="L"):
    """Single-plant pipeline: one embedding, the leaf boxes; depth only for the depth rule (GPU seconds, T4)."""
    t = rec["t"]["embed"] + sum(r["t1"] for r in rec[typ])
    if p["steps"] != "1":
        t += sum(r["t12"][p["neg"]] for r in rec[typ])
    if p["steps"] in ("123", "1234"):
        t += sum(r["t123"][mask_key(dict(p, crf=None))[1]] for r in rec[typ])
    if p["rule"] == "depth":
        t += rec["t"]["depth"]
    if p.get("crf"):                                               # CRF seconds (Kaggle CPU) on top of the SAM source
        t += sum(r["t_crf"][mask_key(p)[1]] for r in rec[typ])
    return t


# ---------------------------------------------------------------- state values (v2.1, as model2/raw_extract)
_VAL_CACHE = {}


def perimeter(m):
    cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    return float(sum(cv2.arcLength(c, True) for c in cs))


def leaf_values(name, rgb, m):
    """Area, perimeter and the v2.1 colour values of one mask. Cached by mask content (many settings agree)."""
    key = (name, hashlib.sha1(np.packbits(m).tobytes()).hexdigest())
    if key in _VAL_CACHE:
        return _VAL_CACHE[key]
    sol = ld.mask_solidity(m) if m.any() else 0.0
    v = {"area_px": int(m.sum()), "perimeter_px": round(perimeter(m), 1) if m.any() else 0.0, "solidity": round(sol, 3),
         "photo_edge": rf.touches_photo_edge(m, EDGE_PX), "measured": False}
    v["colour_withheld"] = (not m.any()) or v["photo_edge"] or sol < MIN_SOL
    out = ld.measure(rgb, m, PARAMS, return_maps=True) if m.any() else {"measured": False}
    if out["measured"]:
        mp = out["_maps"]
        x0, y0 = mp["origin_xy"]
        px, py = mp["xs"] + x0, mp["ys"] + y0
        lab = colour.srgb_to_lab(rgb[py, px])
        lab[:, 0] = mp["L_corr"]
        de = plant_state.delta_e2000_to(lab, np.asarray(out["reference_lab"], np.float64))
        dn = mp["dn"]
        (e0, e1), (c0, c1) = PARAMS["edge_range"], PARAMS["centre_range"]
        edge, centre = (dn >= e0) & (dn < e1), (dn >= c0) & (dn <= c1)
        fr = out["fractions"]
        v.update({"measured": True, "edge_de2000_mean": float(de[edge].mean()) if edge.any() else None,
                  "centre_de2000_mean": float(de[centre].mean()) if centre.any() else None,
                  "abnormal": out["abnormal"], **{c: fr[c] for c in ("yellow", "brown", "pale", "pattern_or_sheen", "shade_or_dark")},
                  "top_abnormal": max(ld.ABNORMAL, key=lambda c: fr[c]) if out["abnormal"] > 0 else "none"})
    _VAL_CACHE[key] = v
    return v


# ---------------------------------------------------------------- accumulators
def new_acc():
    return {"n": 0, "empty": 0, "mask_px": 0, "leak_px": 0, "leak_box": [], "ov_px": 0, "union_px": 0, "moved_px": 0,
            "edge": 0, "sides": {s: 0 for s in ("left", "top", "right", "bottom")}, "photo_edge": 0, "sol": [],
            "imgs": 0, "count_err": 0, "matched": 0, "human": 0, "pred_present": 0, "shoot_h": 0, "shoot_m": 0,
            "small_h": 0, "small_m": 0, "bleed_leaves": 0, "bleed_px": 0, "shift": {v: [] for v in VALUES}, "status_changed": 0, "top_changed": 0, "compared": 0}


def measure_type(acc, pre, post, boxes, H, W):
    if not boxes:
        return
    rects = np.zeros((H, W), np.int16)
    bnds = [rf.box_bounds(b, H, W) for b in boxes]
    for y0, y1, x0, x1 in bnds:
        rects[y0:y1, x0:x1] += 1
    claim = np.sum(pre, axis=0)
    acc["ov_px"] += int((claim >= 2).sum())
    acc["union_px"] += int((claim >= 1).sum())
    for m0, m, (y0, y1, x0, x1) in zip(pre, post, bnds):
        acc["n"] += 1
        acc["moved_px"] += int(m0.sum() - m.sum())
        px = int(m.sum())
        if not px:
            acc["empty"] += 1
            continue
        leak = int((m[y0:y1, x0:x1] & (rects[y0:y1, x0:x1] >= 2)).sum())   # pixels also inside another box
        acc["mask_px"] += px
        acc["leak_px"] += leak
        acc["leak_box"].append(leak / px)
        sides = rf.edge_sides(m, (y0, y1, x0, x1))
        acc["edge"] += bool(sides)
        for s in sides:
            acc["sides"][s] += 1
        acc["photo_edge"] += rf.touches_photo_edge(m, EDGE_PX)
        acc["sol"].append(ld.mask_solidity(m))


def bleed(acc, src, crf, boxes, H, W):
    """CRF growth into another leaf's box: pixels the CRF mask adds (vs its SAM source, both before step 5) that lie
    inside any other leaf box. Counted per leaf (leaves with any such pixel) and in pixels."""
    bnds = [rf.box_bounds(b, H, W) for b in boxes]
    for i, (m0, m) in enumerate(zip(src, crf)):
        grow = m & ~m0
        if not grow.any():
            continue
        other = np.zeros((H, W), bool)
        for j, (y0, y1, x0, x1) in enumerate(bnds):
            if j != i:
                other[y0:y1, x0:x1] = True
        px = int((grow & other).sum())
        acc["bleed_leaves"] += px > 0
        acc["bleed_px"] += px


def crf_records():
    with gzip.open(CRF_RAW / "crf.jsonl.gz", "rt", encoding="utf-8") as f:
        return {d["name"]: d for d in map(json.loads, f)}


def count_vs_human(acc, post, boxes, hum, small_thr, img_area):
    present = [{"box": b[:4]} for b, m in zip(boxes, post) if m.any()]
    pairs = match(hum, present)
    acc["imgs"] += 1
    acc["human"] += len(hum)
    acc["pred_present"] += len(present)
    acc["count_err"] += abs(len(present) - len(hum))
    acc["matched"] += len(pairs)
    got = {i for i, _ in pairs}
    for i, h in enumerate(hum):
        if h.get("stage") == "shoot":
            acc["shoot_h"] += 1
            acc["shoot_m"] += i in got
        if box_area(h["box"]) / img_area <= small_thr:
            acc["small_h"] += 1
            acc["small_m"] += i in got


def shift_rows(acc, name, s, boxes, base_vals, vals):
    rows = []
    for i, (b, v0, v) in enumerate(zip(boxes, base_vals, vals)):
        status0 = "withheld" if v0["colour_withheld"] or not v0["measured"] else "measured"
        status = "withheld" if v["colour_withheld"] or not v["measured"] else "measured"
        acc["status_changed"] += status0 != status
        r = {"photo_id": name, "leaf_id": f"L{i}", "setting": s, "status_baseline": status, "status_setting": status}
        r["status_baseline"] = status0
        both = status0 == status == "measured"
        if both:
            acc["compared"] += 1
            acc["top_changed"] += v0["top_abnormal"] != v["top_abnormal"]
        r["top_abnormal_baseline"], r["top_abnormal_setting"] = v0.get("top_abnormal"), v.get("top_abnormal")
        r["changed_only_by_boundary"] = (status0 != status) or (both and v0["top_abnormal"] != v["top_abnormal"])
        for k in VALUES:
            a, c = v0.get(k), v.get(k)
            d = None
            if a is not None and c is not None and (k in ("area_px", "perimeter_px") or both):
                d = c - a
                acc["shift"][k].append(abs(d) / a if k in ("area_px", "perimeter_px") and a else abs(d))
            r[f"{k}_baseline"], r[f"{k}_setting"], r[f"{k}_change"] = _r(a), _r(c), _r(d)
        rows.append(r)
    return rows


def _r(x):
    return round(x, 4) if isinstance(x, float) else x


def row(phase, s, typ, a):
    p = parse(s)
    sol = np.array(a["sol"]) if a["sol"] else np.array([np.nan])
    r = {"phase": phase, "setting": s, "steps": "+".join(p["steps"]), "neg": p["neg"],
         "band": "-" if p["band"] is None else f"{p['band'][0]}-{p['band'][1]}", "k": p["k"] or "-", "overlap_rule": p["rule"],
         "type": typ, "boxes": a["n"], "empty_masks": a["empty"],
         "leak_px_share": round(a["leak_px"] / max(a["mask_px"], 1), 4),
         "leak_box_mean": round(float(np.mean(a["leak_box"])) if a["leak_box"] else 0, 4),
         "overlap_before_px": a["ov_px"], "overlap_before_share": round(a["ov_px"] / max(a["union_px"], 1), 4),
         "moved_by_rule_px": a["moved_px"],
         "touches_box_edge_rate": round(a["edge"] / max(a["n"] - a["empty"], 1), 4),
         **{f"edge_{k}": a["sides"][k] for k in a["sides"]},
         "photo_edge_rate": round(a["photo_edge"] / max(a["n"] - a["empty"], 1), 4),
         "solidity_p10": round(float(np.nanpercentile(sol, 10)), 3), "solidity_median": round(float(np.nanmedian(sol)), 3),
         "solidity_below_0.43_share": round(float(np.mean(sol < MIN_SOL)) if a["sol"] else 0, 4)}
    if typ == "L":
        r.update({"photos": a["imgs"], "human_leaves": a["human"], "leaves_with_mask": a["pred_present"],
                  "matched": a["matched"], "matched_rate": round(a["matched"] / max(a["human"], 1), 4),
                  "count_abs_error": a["count_err"],
                  "shoot_matched_rate": round(a["shoot_m"] / max(a["shoot_h"], 1), 4), "shoots": a["shoot_h"],
                  "small_matched_rate": round(a["small_m"] / max(a["small_h"], 1), 4), "small_leaves": a["small_h"],
                  "leaves_compared": a["compared"], "status_changed": a["status_changed"], "top_abnormal_changed": a["top_changed"]})
        for k in VALUES:
            x = np.array(a["shift"][k]) if a["shift"][k] else np.array([np.nan])
            unit = "rel" if k in ("area_px", "perimeter_px") else "abs"
            r[f"{k}_{unit}change_median"] = round(float(np.nanmedian(x)), 4)
            r[f"{k}_{unit}change_p90"] = round(float(np.nanpercentile(x, 90)), 4)
    if p.get("crf"):
        r.update({"crf": p["crf"], "crf_bleed_leaves": a["bleed_leaves"], "crf_bleed_px": a["bleed_px"]})
    return r


def small_threshold(ims):
    """Bottom quartile of the human leaf box areas (share of image area) on the scored photos: 'small leaves'."""
    areas = []
    for im in ims:
        W, H = im["size"]
        areas += [box_area(h["box"]) / (W * H) for h in human_boxes(im["name"], W, H)["L"]]
    return float(np.percentile(areas, 25)), len(areas)


def load_rgb(name):
    return np.asarray(Image.open(DS / "ds_leafbox" / f"{name}.jpg").convert("RGB"))


def depth_of(depth_all, name, W, H):
    return cv2.resize(depth_all[name].astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)


# ---------------------------------------------------------------- evaluation
def evaluate(phase, sweep_steps, sweep_neg=None):
    job = json.load(open(JOB, encoding="utf-8"))
    ims = single_plant(job)
    by_name = {im["name"]: im for im in ims}
    ids = settings(phase, sweep_steps, sweep_neg)
    small_thr, n_small_pool = small_threshold(ims)
    depth_all = np.load(RAW / "depth.npz")
    acc = {(s, t): new_acc() for s in ids for t in "LC"}
    times = {s: [] for s in ids + [BASELINE]}
    shifts, t0 = [], time.time()
    crf = crf_records() if phase == "crf" else {}
    if crf:
        by_name = {k: v for k, v in by_name.items() if k in crf}  # a smoke CRF output covers only a few photos
    for n, rec in enumerate(records(set(by_name))):
        im = by_name[rec["name"]]
        W, H = rec["size"]
        for r, c in zip(rec["L"], crf.get(rec["name"], {}).get("L", [])):
            r["crf"], r["t_crf"] = c["crf"], c["t_crf"]
        rgb = load_rgb(rec["name"])
        depth = depth_of(depth_all, rec["name"], W, H)
        hum = human_boxes(rec["name"], W, H)
        post_t = {s: 0.0 for s in times}
        for typ in "LC":
            boxes = [b[:4] for b in im[typ]]
            scores = [b[4] for b in im[typ]]
            cache = {}
            _, base_post, sec = final_masks(rec[typ], boxes, parse(BASELINE), H, W, depth, scores, cache)
            if typ == "L":
                post_t[BASELINE] += sec
                base_vals = [leaf_values(rec["name"], rgb, m) for m in base_post]
            for s in ids:
                if parse(s)["crf"] and typ != "L":                 # CRF was run on leaf boxes only
                    continue
                pre, post, sec = final_masks(rec[typ], boxes, parse(s), H, W, depth, scores, cache)
                measure_type(acc[(s, typ)], pre, post, boxes, H, W)
                if parse(s)["crf"]:
                    src = final_masks(rec[typ], boxes, dict(parse(s), crf=None), H, W, depth, scores, cache)[0]
                    bleed(acc[(s, typ)], src, pre, boxes, H, W)
                if typ == "L":
                    post_t[s] += sec
                    count_vs_human(acc[(s, typ)], post, boxes, hum["L"], small_thr, W * H)
                    vals = [leaf_values(rec["name"], rgb, m) for m in post]
                    rows = shift_rows(acc[(s, typ)], rec["name"], s, boxes, base_vals, vals)
                    if s != BASELINE:
                        shifts += rows
        for s in post_t:
            times[s].append(gpu_seconds(rec, parse(s)) + post_t[s])
        print(phase, n, rec["name"], round(time.time() - t0), "s", flush=True)
    rows = [row(phase, s, t, acc[(s, t)]) for s in ids for t in "LC" if not (parse(s)["crf"] and t == "C")]
    base = np.array(times[BASELINE])
    rt = [{"phase": phase, "setting": s, "photos": len(base),
           "baseline_s_median": round(float(np.median(base)), 3),
           "extra_s_median": round(float(np.median(np.array(times[s]) - base)), 3),
           "extra_s_worst": round(float(np.max(np.array(times[s]) - base)), 3)} for s in ids]
    merge_csv(RUN / "summary.csv", rows, phase)
    merge_csv(RUN / "runtime.csv", rt, phase)
    merge_csv(RUN / "value_shift.csv", [dict(r, phase=phase) for r in shifts], phase)
    (RUN / f"eval_{phase}_info.json").write_text(json.dumps({
        "phase": phase, "settings": ids, "photos": sorted(by_name), "photo_rule": "v14 images with exactly one human canopy box",
        "small_leaf_threshold_share_of_image": small_thr, "small_pool_leaves": n_small_pool,
        "min_solidity": MIN_SOL, "hole_fill_max_px": HOLE, "depth_rule_params": DEPTH_PARAMS,
        "value_change_units": "area / perimeter: |change| / baseline; colour values: |change| in their own unit (dE2000, fraction); only leaves measured in both",
        "runtime_note": "SAM / depth seconds on the Kaggle T4 (leaf boxes only, one embedding); hole fill and overlap rules on this PC CPU",
        "seconds": round(time.time() - t0)}, indent=1), encoding="utf-8")
    print("done", phase, len(ids), "settings", round(time.time() - t0), "s")


def merge_csv(path, rows, phase):
    old = list(csv.DictReader(open(path, encoding="utf-8"))) if path.exists() else []
    allr = [r for r in old if r["phase"] != phase] + rows
    keys = list(dict.fromkeys(k for r in allr for k in r))
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(allr)


# ---------------------------------------------------------------- check images + refine.json
COLOURS = [(230, 25, 75), (60, 180, 75), (255, 225, 25), (0, 130, 200), (245, 130, 48), (145, 30, 180), (70, 240, 240),
           (240, 50, 230), (210, 245, 60), (250, 190, 212), (0, 128, 128), (220, 190, 255), (170, 110, 40), (128, 0, 0)]


def panel(rgb, boxes, masks, title):
    img = rgb.copy()
    for i, (b, m) in enumerate(zip(boxes, masks)):
        c = np.array(COLOURS[i % len(COLOURS)], np.float32)
        img[m] = (0.45 * img[m] + 0.55 * c).astype(np.uint8)
        cv2.rectangle(img, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), tuple(int(v) for v in c), 2)
    cv2.rectangle(img, (0, 0), (img.shape[1], 34), (0, 0, 0), -1)
    cv2.putText(img, title, (6, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    return img


def leaf_json(i, b, m, H, W, p, rec_box):
    bb = rf.box_bounds(b, H, W)
    sides = rf.edge_sides(m, bb)
    key = mask_key(p)
    sol = ld.mask_solidity(m) if m.any() else None
    return {"leaf_id": f"L{i}", "xyxy": [round(v, 2) for v in b[:4]], "mask_rle": rf.rle(m, bb), "mask_px": int(m.sum()),
            "touches_box_edge": bool(sides), "edge_sides": sides, "box_clipped": bool(sides),
            "photo_edge": rf.touches_photo_edge(m, EDGE_PX), "solidity": None if sol is None else round(sol, 3),
            "colour_withheld": sol is None or rf.touches_photo_edge(m, EDGE_PX) or sol < MIN_SOL,
            "steps_applied": list(p["steps"]),
            "neg_points": rec_box["neg"].get(p["neg"], []) if p["steps"] != "1" else [],
            "band_points": rec_box["band"].get(key[1], []) if p["steps"] in ("123", "1234") else [],
            "overlap_rule": p["rule"], "source": ["yolo_v14_leaf", "sam2.1"], "is_proposal": True}


def thin_changed(base, other):
    """Changed pixels within 3 px of the baseline mask border: petioles, thin margins and tips (a proxy)."""
    n = 0
    for m0, m in zip(base, other):
        if m0.any():
            d = cv2.distanceTransform(m0.astype(np.uint8), cv2.DIST_L2, 3)
            n += int(((m0 != m) & ((d <= 3) | ~m0)).sum())
    return n


def render(chosen):
    job = json.load(open(JOB, encoding="utf-8"))
    ims = single_plant(job)
    by_name = {im["name"]: im for im in ims}
    var = variegated_names(job)
    shown = [BASELINE] + chosen
    depth_all = np.load(RAW / "depth.npz")
    small_thr, _ = small_threshold(ims)
    out_json = RUN / "refine_json"
    out_json.mkdir(exist_ok=True)
    cand = {k: [] for k in ("overlapping_leaves", "small_leaves", "petiole_thin_parts", "variegated_silver", "box_edge")}
    for rec in records(set(by_name)):
        im = by_name[rec["name"]]
        W, H = rec["size"]
        depth = depth_of(depth_all, rec["name"], W, H)
        hum = human_boxes(rec["name"], W, H)
        boxes, scores = [b[:4] for b in im["L"]], [b[4] for b in im["L"]]
        doc = {"photo_id": rec["name"], "image_size": [W, H], "fold_model": im["fold"],
               "note": "leaf masks are proposals (held-out v14 fold model boxes + SAM 2.1 base+); one entry per setting",
               "settings": {}}
        res, cache = {}, {}
        for s in shown:
            pre, post, _ = final_masks(rec["L"], boxes, parse(s), H, W, depth, scores, cache)
            res[s] = (pre, post)
            doc["settings"][s] = [leaf_json(i, b, m, H, W, parse(s), rb) for i, (b, m, rb) in enumerate(zip(boxes, post, rec["L"]))]
        (out_json / f"{rec['name']}.refine.json").write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
        pre0 = res[BASELINE][0]
        cand["overlapping_leaves"].append((int((np.sum(pre0, axis=0) >= 2).sum()) if pre0 else 0, rec["name"]))
        cand["small_leaves"].append((sum(box_area(h["box"]) / (W * H) <= small_thr for h in hum["L"]), rec["name"]))
        cand["petiole_thin_parts"].append((max(thin_changed(res[BASELINE][1], res[s][1]) for s in chosen) if boxes else 0, rec["name"]))
        cand["variegated_silver"].append((len(boxes) if rec["name"] in var else 0, rec["name"]))
        cand["box_edge"].append((sum(bool(rf.edge_sides(m, rf.box_bounds(b, H, W))) for b, m in zip(boxes, res[chosen[0]][1])), rec["name"]))
    picks, used = [], set()
    for cat in cand:
        got = 0
        for v, n in sorted(cand[cat], reverse=True):
            if got >= 6:
                break
            if n not in used and v > 0:
                picks.append((cat, n, v))
                used.add(n)
                got += 1
    for v, n in sorted(cand["overlapping_leaves"], reverse=True):   # top up to 30 when a category ran short
        if len(picks) >= 30:
            break
        if n not in used:
            picks.append(("overlapping_leaves", n, v))
            used.add(n)
    for j, (cat, n, v) in enumerate(picks, 1):
        rgb = load_rgb(n)
        doc = json.load(open(out_json / f"{n}.refine.json", encoding="utf-8"))
        H, W = rgb.shape[:2]
        tiles = [panel(rgb, [b["xyxy"] for b in doc["settings"][s]], [rf.unrle(b["mask_rle"], H, W) for b in doc["settings"][s]],
                       ("BASELINE " if s == BASELINE else "") + s) for s in shown]
        sheet = np.concatenate(tiles, axis=1)
        scale = 2100 / sheet.shape[1]
        sheet = cv2.resize(sheet, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        # imencode + tofile: cv2.imwrite fails silently on the non-ASCII OneDrive path
        cv2.imencode(".jpg", sheet[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tofile(str(RUN / f"check_{j:02d}_{cat}_{n}.jpg"))
    (RUN / "check_list.json").write_text(json.dumps({
        "shown": shown, "picks": [{"category": c, "photo": n, "score": v} for c, n, v in picks],
        "rule": "up to 6 photos per category, highest score first, each photo once: overlapping_leaves = baseline leaf pixels claimed twice; "
                "small_leaves = human leaves in the bottom area quartile; petiole_thin_parts = pixels that change within 3 px of the baseline "
                "mask border (petioles, margins, tips; a proxy); variegated_silver = photos in the existing auto variegated split "
                "(ds_foliage_variegated, a proposal), ranked by leaf count; box_edge = leaf masks touching their box in the first shown setting"},
        indent=1), encoding="utf-8")
    print("rendered", len(picks))


DROP_FOR_CRF = ("check_12_", "check_18_", "check_23_", "check_29_", "check_30_")   # lowest-ranked pick of each category


def render_crf():
    """5 CRF before/after sheets (s1 score | s1 + CRF P1 | P2 | P3) replacing the lowest-ranked old check image of each
    category, so the folder stays at 30 images. Picks: 2 variegated photos, 2 'leaves on green neighbours' (most CRF
    change inside box overlaps), 1 thin petiole area (most CRF change within 3 px of the source border)."""
    job = json.load(open(JOB, encoding="utf-8"))
    ims = {im["name"]: im for im in single_plant(job)}
    var = variegated_names(job)
    crf = crf_records()
    pks = list(CFG["crf"]["params"])
    src_s = BASELINE
    cand = {"variegated_silver": [], "green_neighbours": [], "petiole_thin_parts": []}
    for rec in records(set(ims) & set(crf)):
        W, H = rec["size"]
        boxes = [b[:4] for b in ims[rec["name"]]["L"]]
        src = [rf.unrle(r["s1"], H, W) for r in rec["L"]]
        out = [[rf.unrle(c["crf"][f"s1|{pk}"], H, W) for c in crf[rec["name"]]["L"]] for pk in pks]
        rects = np.zeros((H, W), np.int16)
        for y0, y1, x0, x1 in (rf.box_bounds(b, H, W) for b in boxes):
            rects[y0:y1, x0:x1] += 1
        changed = sum(int((m0 != m).sum()) for ms in out for m0, m in zip(src, ms))
        in_overlap = sum(int(((m0 != m) & (rects >= 2)).sum()) for ms in out for m0, m in zip(src, ms))
        cand["variegated_silver"].append((changed if rec["name"] in var else 0, rec["name"]))
        cand["green_neighbours"].append((in_overlap, rec["name"]))
        cand["petiole_thin_parts"].append((max(thin_changed(src, ms) for ms in out), rec["name"]))
    picks, used = [], set()
    for cat, n_want in (("variegated_silver", 2), ("green_neighbours", 2), ("petiole_thin_parts", 1)):
        for v, n in sorted(cand[cat], reverse=True):
            if sum(c == cat for c, _, _ in picks) >= n_want:
                break
            if n not in used and v > 0:
                picks.append((cat, n, v))
                used.add(n)
    for f in RUN.glob("check_*.jpg"):
        if f.name.startswith(DROP_FOR_CRF):
            f.unlink()
    cl = json.load(open(RUN / "check_list.json", encoding="utf-8"))
    kept = [f.name for f in RUN.glob("check_*.jpg") if not f.name.startswith("check_crf_")]
    cl["picks"] = [p for p in cl["picks"] if any(p["photo"] in k for k in kept)]
    for j, (cat, n, v) in enumerate(picks, 1):
        rgb = load_rgb(n)
        H, W = rgb.shape[:2]
        boxes = [b[:4] for b in ims[n]["L"]]
        scores = [b[4] for b in ims[n]["L"]]
        depth = np.zeros((H, W), np.float32)
        rec = next(records({n}))
        for r, c in zip(rec["L"], crf[n]["L"]):
            r["crf"], r["t_crf"] = c["crf"], c["t_crf"]
        tiles, cache = [], {}
        for s in [src_s] + [f"{src_s}|crf:{pk}" for pk in pks]:
            _, post, _ = final_masks(rec["L"], boxes, parse(s), H, W, depth, scores, cache)
            tiles.append(panel(rgb, boxes, post, ("BEFORE " if s == src_s else "") + s))
        sheet = np.concatenate(tiles, axis=1)
        sheet = cv2.resize(sheet, None, fx=2400 / sheet.shape[1], fy=2400 / sheet.shape[1], interpolation=cv2.INTER_AREA)
        cv2.imencode(".jpg", sheet[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tofile(str(RUN / f"check_crf_{j:02d}_{cat}_{n}.jpg"))
    cl["crf_picks"] = [{"category": c, "photo": n, "score": v} for c, n, v in picks]
    cl["crf_shown"] = [src_s] + [f"{src_s}|crf:{pk}" for pk in pks]
    cl["crf_rule"] = ("replaced the lowest-ranked old check image of each category (" + ", ".join(DROP_FOR_CRF) + "); "
                      "variegated = most changed pixels on variegated photos; green_neighbours = most changed pixels inside "
                      "box overlaps; petiole_thin_parts = most changed pixels within 3 px of the source border")
    (RUN / "check_list.json").write_text(json.dumps(cl, indent=1), encoding="utf-8")
    print(len(picks), "CRF check images;", len(list(RUN.glob("check_*.jpg"))), "check images in total")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=("reduced", "sweep", "crf"))
    ap.add_argument("--sweep-steps", default="123,1234")
    ap.add_argument("--sweep-neg", default="", help="comma list; default both variants")
    ap.add_argument("--render", default="")
    ap.add_argument("--render-crf", action="store_true")
    a = ap.parse_args()
    if a.render_crf:
        render_crf()
    elif a.render:
        render(a.render.split(","))
    else:
        evaluate(a.phase, a.sweep_steps.split(","), [x for x in a.sweep_neg.split(",") if x] or None)
