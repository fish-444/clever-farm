"""Alocasia organs, G4 round 2 (decision C39 addendum, owner 2026-11-30): model lines on 20 new photos for the owner to judge.

  python -m phone_analysis.organ_g4r2 prepare            # CONTRACT, the 20 photos and their items, the kernel folder
  python -m phone_analysis.organ_g4r2 proposals <folder> # kernel output -> line proposals per item (data/proposals/...)
  python -m phone_analysis.organ_g4r2 page               # the second page (outside OneDrive), same human_dir as G1
  python -m phone_analysis.organ_g4r2 score              # accepted / rejected / owner-drawn per item, after the owner's pass

One model (+clDice, the g4 train block) is trained on all 26 G4 photos and predicts the whole work image of each new
photo (long side 1024). Each predicted component is skeletonised; every kept path is one proposed line. Proposals are
never truth: a line counts only after the owner accepts it on the page.
"""

import hashlib
import json
import random
import shutil
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from phone_analysis import common, organ_depth, organ_g4, organ_graph, organs

KERNEL_SRC = organ_g4.KERNEL_SRC
TOOL_VERSION = "phone_analysis.organ_g4r2 1.0"


def _cfg(block: str = "g4r2"):
    cfg = organs.load()
    rc = cfg[block]
    return cfg, rc, cfg[rc.get("train_block", "g4")]


def out_dir(rc) -> Path:
    return common.REPO_ROOT / "runs" / rc["run_id"]


def params_sha(rc, gc) -> str:
    keep = [TOOL_VERSION, organs._clean(rc), organs._clean(gc["train"]), organs._clean(gc["losses"]), gc["labels_dataset"]["id"], gc["photos_dataset"]["id"]]
    return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()


def declare(rc, gc) -> None:
    contract = out_dir(rc) / "CONTRACT.md"
    sha = params_sha(rc, gc)
    if not contract.exists():
        organs.write_new(contract, f"""# CONTRACT — {rc['run_id']} (organs G4 round {rc.get('round_tag', 'g4r2')}: model line proposals on new photos, owner judges)

Written before the photos were chosen, the kernel was pushed or any prediction was seen. Decision C39 addendum
(owner 2026-11-30). params_sha256: {sha}. Tool: {TOOL_VERSION}. Kernel code: phone_analysis/kaggle/organ_axial_kernel.py
with FINAL_PLAN set (the G4 cross-validation path is unchanged). Training block (from g4, unchanged):

{json.dumps(organs._clean(gc['train']), ensure_ascii=False, indent=1)}
losses: {json.dumps(organs._clean(gc['losses']), ensure_ascii=False)}
training data: {gc['labels_dataset']['id']} (labels.json of {gc['run_id']}) + {gc['photos_dataset']['id']}

Round 2:

{json.dumps(organs._clean(rc), ensure_ascii=False, indent=1)}

The score is what the owner does on the page: accepted, rejected (A or deleted), owner-drawn lines. No threshold, no verdict.
Proposals stay proposals; a change of any value above is a new run_id.
""", text=True)
    elif f"params_sha256: {sha}" not in contract.read_text(encoding="utf-8"):
        raise SystemExit(f"{contract} declares other parameters; a change is a new run_id")


def photos_dir(gc) -> Path:
    return (common.REPO_ROOT / gc["photos_dataset"]["photos_json"]).parent


def choose(cfg, rc, gc) -> list[str]:
    import csv
    pr = rc["photos"]
    with open(common.REPO_ROOT / cfg["sources"]["photo_views_csv"], encoding="utf-8", newline="") as fh:
        views = list(csv.DictReader(fh))
    in_ds = {p["file_id"] for p in organs._json(common.REPO_ROOT / gc["photos_dataset"]["photos_json"])["photos"]}
    g1 = {p for g in cfg["sample"]["scene_groups"] for p in g}
    used = set(earlier_photos(cfg, rc))
    pool = sorted(r["file_id"] for r in views if r["view"] in pr["views"] and r["petiole_clear"] == pr["petiole_clear"]
                  and (r["file_id"] in in_ds or not pr["in_photos_dataset"]) and (r["file_id"] not in g1 or not pr["not_in_g1_scene_groups"]) and r["file_id"] not in used)
    if len(pool) < pr["count"]:
        raise SystemExit(f"only {len(pool)} candidate photos")
    return sorted(random.Random(pr["seed"]).sample(pool, pr["count"])), len(pool)


def earlier_photos(cfg, rc) -> list[str]:
    """Photos of the earlier rounds named in rc["exclude_rounds"] (never chosen again)."""
    out = []
    for key in rc.get("exclude_rounds", []):
        out += [p["file_id"] for p in organs._json(sample_path(cfg[key]))["photos"]]
    return out


def round_items(cfg, photo_ids: list[str], rc=None) -> list[dict]:
    """The G1 item rule for the chosen photos; scene groups numbered after the G1 ones and the earlier rounds."""
    rc = rc or cfg["g4r2"]
    n = len(cfg["sample"]["scene_groups"]) + len(earlier_photos(cfg, rc))
    found = organs.items({**cfg, "sample": {**cfg["sample"], "scene_groups": [[p] for p in photo_ids]}})
    return [{**i, "scene_group": i["scene_group"] + n, "round": rc.get("round_tag", "g4r2")} for i in found]


def sample_path(rc) -> Path:
    return out_dir(rc) / rc.get("sample_file", "sample_r2.json")


def prepare(block: str = "g4r2") -> dict:
    cfg, rc, gc = _cfg(block)
    declare(rc, gc)
    chosen, pool = choose(cfg, rc, gc)
    found = round_items(cfg, chosen, rc)
    meta = {p["file_id"]: p for p in organs._json(common.REPO_ROOT / gc["photos_dataset"]["photos_json"])["photos"]}
    predict = []
    for pid in chosen:
        path = photos_dir(gc) / f"{pid}.jpg"
        with Image.open(path) as im:
            if list(im.size) != meta[pid]["work_size"]:
                raise SystemExit(f"{path}: size {im.size} differs from photos.json")
        predict.append({"file_id": pid, "file": f"{pid}.jpg", "sha256": organ_depth.sha256_file(path), "work_size": meta[pid]["work_size"], "scale": meta[pid]["scale"]})
    doc = {"run_id": rc["run_id"], "rule": rc["photos"]["rule"], "candidates": pool, "photos": predict, "items": found}
    if sample_path(rc).exists():
        if organs._json(sample_path(rc))["photos"] != predict:
            raise SystemExit(f"{sample_path(rc)} exists with other photos")
    else:
        organs.write_new(sample_path(rc), doc)
    m = rc["model"]
    plan = {"run_id": rc["run_id"], "loss": m["loss"], "long_side": m["inference_long_side_px"], "threshold": m["threshold"],
            "predict": [{k: p[k] for k in ("file_id", "file", "sha256", "work_size")} for p in predict]}
    src = KERNEL_SRC.read_text(encoding="utf-8")
    if src.count("\nFINAL_PLAN = None\n") != 1:
        raise SystemExit("kernel source: FINAL_PLAN line not found once")
    k_dir = Path(rc["work_dir"]) / "kaggle" / "k_final"
    k_dir.mkdir(parents=True, exist_ok=True)
    text = src.replace("\nFINAL_PLAN = None\n", "\nFINAL_PLAN = " + json.dumps(plan) + "\n")
    if rc.get("train_block", "g4") != "g4":                  # several labels.json are mounted: pick the training block's
        if text.count("\nLABELS_RUN = None\n") != 1:
            raise SystemExit("kernel source: LABELS_RUN line not found once")
        text = text.replace("\nLABELS_RUN = None\n", f"\nLABELS_RUN = {json.dumps(gc['run_id'])}\n")
    (k_dir / "kernel.py").write_text(text, encoding="utf-8", newline="\n")
    (k_dir / "kernel-metadata.json").write_text(json.dumps({
        "id": rc["kernel"]["id"], "title": rc["kernel"]["id"].split("/")[1], "code_file": "kernel.py", "language": "python", "kernel_type": "script",
        "is_private": True, "enable_gpu": True, "enable_tpu": False, "enable_internet": rc["kernel"]["internet"],
        "dataset_sources": [gc["photos_dataset"]["id"], gc["labels_dataset"]["id"]] + ([gc["reuse_images"]["id"]] if gc.get("reuse_images") else []), "kernel_sources": [], "competition_sources": [], "model_sources": [],
        "machine_shape": rc["kernel"]["gpu"]}, indent=1), encoding="utf-8")
    return {"photos": chosen, "candidates": pool, "items": len(found), "canopy_items": sum(i["kind"] == "canopy" for i in found),
            "whole_photo_items": sum(i["kind"] == "whole_photo" for i in found), "kernel_dir": k_dir.as_posix()}


# ---------------------------------------------------------------- probability map -> lines
def lines_from_prob(prob_u8: np.ndarray, threshold: float, lc: dict) -> list[dict]:
    """Proposed lines in work pixels: per component >= min_component_px, the pruned skeleton paths >= min_path_px."""
    binary = (prob_u8.astype(np.float32) / 255.0) >= threshold
    n, labels, stats, _ = cv2.connectedComponentsWithStats(binary.astype(np.uint8), connectivity=8)
    out = []
    for c in range(1, n):
        if stats[c, cv2.CC_STAT_AREA] < lc["min_component_px"]:
            continue
        x, y, w, h = (int(v) for v in stats[c, :4])
        pad = 2
        x0, y0 = max(0, x - pad), max(0, y - pad)
        sub = labels[y0:y + h + pad, x0:x + w + pad] == c
        skel, distance = organ_graph.skeleton(sub)
        if skel.sum() < np.ceil(lc["min_path_px"] / np.sqrt(2)) + 1:   # too few pixels for any path >= min_path_px (skan also fails on path-less skeletons)
            continue
        g = organ_graph.graph(skel, distance, origin_xy=(x0, y0))
        g, _ = organ_graph.prune(g, distance, [], lc["prune"], origin_xy=(x0, y0))
        for path in g["paths"]:
            if path["length_px"] < lc["min_path_px"]:
                continue
            pts = np.asarray(path["coords"], np.float32).reshape(-1, 1, 2)
            simple = cv2.approxPolyDP(pts, lc["simplify_px"], False).reshape(-1, 2)
            if len(simple) < 2:
                simple = pts.reshape(-1, 2)[[0, -1]]
            if simple[0][1] < simple[-1][1]:            # start at the lower end (plant-base side)
                simple = simple[::-1]
            mean_prob = float(prob_u8[np.clip(pts[:, 0, 1].astype(int), 0, prob_u8.shape[0] - 1),
                                      np.clip(pts[:, 0, 0].astype(int), 0, prob_u8.shape[1] - 1)].mean() / 255.0)
            out.append({"points_work": simple.round(1).tolist(), "width_work": max(1.0, float(path["width_px"]["med"])),
                        "length_work": float(path["length_px"]), "component": c, "mean_prob": round(mean_prob, 3)})
    return out


def assign(points_photo, items: list[dict]):
    """The item whose crop holds most of the points (first item on ties); None when no point is inside any crop."""
    best, best_n = None, 0
    for it in items:
        x0, y0, x1, y1 = it["crop"]
        k = sum(x0 <= x < x1 and y0 <= y < y1 for x, y in points_photo)
        if k > best_n:
            best, best_n = it, k
    return best


def proposals(folder: str, block: str = "g4r2") -> dict:
    cfg, rc, gc = _cfg(block)
    declare(rc, gc)
    src = Path(folder)
    sample = organs._json(sample_path(rc))
    pred = organs._json(src / "predict.json")
    pred_sha = {p["file_id"]: p["png_sha256"] for p in pred["photos"]}
    lc, m = rc["lines"], rc["model"]
    dst = common.REPO_ROOT / rc["proposal_dir"]
    made, dropped, per_photo = 0, 0, {}
    for p in sample["photos"]:
        png = src / "predict" / f"{p['file_id']}.png"
        if organ_depth.sha256_file(png) != pred_sha[p["file_id"]]:
            raise SystemExit(f"{png}: sha256 differs from predict.json")
        prob = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)
        if [prob.shape[1], prob.shape[0]] != p["work_size"]:
            raise SystemExit(f"{png}: size differs from the work image")
        items = [i for i in sample["items"] if i["photo_id"] == p["file_id"]]
        by_item = {i["item_id"]: [] for i in items}
        lines = lines_from_prob(prob, m["threshold"], lc)
        for ln in lines:
            photo_pts = [[x / p["scale"], y / p["scale"]] for x, y in ln["points_work"]]
            it = assign(photo_pts, items)
            if it is None:
                dropped += 1
                continue
            x0, y0 = it["crop"][:2]
            pts_item = [[int(round(x - x0)), int(round(y - y0))] for x, y in photo_pts]
            if len({tuple(q) for q in pts_item}) < 2:
                dropped += 1
                continue
            width = max(lc["min_width_px"], int(round(ln["width_work"] / p["scale"])))
            by_item[it["item_id"]].append({"points": pts_item, "width_px": width, "mean_prob": ln["mean_prob"], "length_photo_px": round(ln["length_work"] / p["scale"], 1)})
        per_photo[p["file_id"]] = {"lines": len(lines), "items": {k: len(v) for k, v in by_item.items()}}
        for item_id, item_lines in by_item.items():
            for k, ln in enumerate(item_lines, start=1):
                ln["model_id"] = f"m{k}"
                ln["sha256"] = hashlib.sha256(json.dumps([ln["points"], ln["width_px"]]).encode()).hexdigest()
            doc = {"schema": "organ-axial-model-proposal-1", "label_source": "auto_proposal", "proposal": rc["proposal_name"], "run_id": rc["run_id"],
                   "item_id": item_id, "photo_id": p["file_id"], "kernel": rc["kernel"]["id"], "prob_png_sha256": pred_sha[p["file_id"]],
                   "coordinates": "item (crop) pixels; photo = crop origin + item pixels; first point = the lower end",
                   "crop": next(i["crop"] for i in items if i["item_id"] == item_id), "lines": item_lines}
            target = dst / f"{item_id}.json"
            if target.exists():
                if organs._json(target)["lines"] != item_lines:
                    raise SystemExit(f"{target} exists with other lines")
            else:
                organs.write_new(target, doc)
                made += 1
    res = out_dir(rc) / "results"
    for name in ("predict.json", "run_info.json", "train_log.csv"):
        if (src / name).exists() and not (res / name).exists():
            res.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src / name, res / name)
    summary = {"proposal_files_made": made, "lines_dropped_outside_items": dropped, "per_photo": per_photo,
               "lines_total": sum(sum(v["items"].values()) for v in per_photo.values())}
    target = out_dir(rc) / "proposals_summary.json"
    if not target.exists():
        organs.write_new(target, summary)
    return summary


def model_lines(rc, items) -> dict:
    root = common.REPO_ROOT / rc["proposal_dir"]
    out = {}
    for it in items:
        path = root / f"{it['item_id']}.json"
        if path.exists():
            out[it["item_id"]] = [{k: ln[k] for k in ("model_id", "points", "width_px", "sha256")} for ln in organs._json(path)["lines"]]
    return {"proposal_name": rc["proposal_name"], "items": out}


def page(block: str = "g4r2") -> dict:
    cfg, rc, gc = _cfg(block)
    declare(rc, gc)
    items = organs._json(sample_path(rc))["items"]
    page_dir = Path(rc["page_dir"])
    local = {**cfg, "page": {**cfg["page"], "dir": rc["page_dir"]}}
    ml = model_lines(rc, items)
    organs.build_page(local, items, page_dir, ml)
    (page_dir / "proposals.js").write_text("window.ORGAN_PROPOSALS = {};\n", encoding="utf-8")
    return {"page": (page_dir / "index.html").as_posix(), "items": len(items), "items_with_model_lines": len(ml["items"]),
            "model_lines": sum(len(v) for v in ml["items"].values())}


def score(block: str = "g4r2") -> dict:
    cfg, rc, gc = _cfg(block)
    items = organs._json(sample_path(rc))["items"]
    answers = organs.read_answers(cfg)
    ml = model_lines(rc, items)["items"]
    rows, tot = [], {"model_lines": 0, "accepted": 0, "rejected": 0, "owner_drawn": 0, "items_answered": 0, "items_no_petiole": 0}
    for it in items:
        a = answers.get(it["item_id"])
        n_model = len(ml.get(it["item_id"], []))
        tot["model_lines"] += n_model
        if not a:
            rows.append({"item_id": it["item_id"], "answered": False, "model_lines": n_model})
            continue
        v = (a.get("model_review") or {}).get("verdicts", {})
        acc = sum(x == "accepted" for x in v.values())
        rej = n_model - acc
        own = sum(1 for x in a.get("axial", []) if not x.get("model"))
        tot["accepted"] += acc
        tot["rejected"] += rej
        tot["owner_drawn"] += own
        tot["items_answered"] += 1
        tot["items_no_petiole"] += a.get("status") == "no_petiole_visible"
        rows.append({"item_id": it["item_id"], "answered": True, "status": a.get("status"), "model_lines": n_model, "accepted": acc, "rejected": rej, "owner_drawn": own})
    answered_model = sum(r["model_lines"] for r in rows if r.get("answered"))
    tot["accepted_share_of_model_lines"] = round(tot["accepted"] / answered_model, 3) if answered_model else None
    tot["model_share_of_final_lines"] = round(tot["accepted"] / (tot["accepted"] + tot["owner_drawn"]), 3) if tot["accepted"] + tot["owner_drawn"] else None
    return {"note": "counts of the owner's page actions; accepted = model line kept, rejected = A or deleted, owner_drawn = lines the owner drew; no threshold, no verdict",
            "totals": tot, "items": rows}


def main(argv=None) -> int:
    parser = common.make_parser("organ_g4r2", "Organs G4 round 2: model line proposals on new photos for the owner.")
    parser.add_argument("step", choices=["prepare", "proposals", "page", "score"])
    parser.add_argument("folder", nargs="?")
    parser.add_argument("--block", default="g4r2", help="config block of config/organs.json (g4r2, g4r3)")
    steps = {"prepare": lambda a: prepare(a.block), "proposals": lambda a: proposals(a.folder, a.block), "page": lambda a: page(a.block), "score": lambda a: score(a.block)}
    return common.run_cli("organ_g4r2", parser, lambda a: (common.EXIT_OK, {"step": a.step, **steps[a.step](a)}), argv)


if __name__ == "__main__":
    raise SystemExit(main())
