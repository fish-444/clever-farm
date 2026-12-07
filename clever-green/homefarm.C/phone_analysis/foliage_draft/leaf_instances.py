"""Leaf instance masks inside the leaf boxes of the v14 leaf box detector, on the 267 photos (owner request 2026-11-24).

  python -m phone_analysis.foliage_draft.leaf_instances job    # canopy set + SAM job dataset + kernel folder
  python -m phone_analysis.foliage_draft.leaf_instances post   # after the kernel: clean-up, flags, canopy, proposals

Proposals only (public SAM 2.1 masks inside detector boxes), written under data/proposals/foliage_box_v1/ — never
human/. Coordinates: original-photo pixels (EXIF orientation applied).
"""

import collections
import json
import shutil
import sys

import numpy as np

from phone_analysis import common, masks
from phone_analysis.foliage_draft import kernels, leaf_filter, run


def canopy_set(cfg: dict, photos: list[dict]) -> dict:
    """{file_id: [{"canopy_id", "box", "box_source", "score", "flags"}]}: the canopy model's boxes; where it found none,
    the merged v2 boxes; where those are missing too, the whole photo."""
    li = cfg["leaf_instances"]
    model = kernels.load_json(common.REPO_ROOT / li["canopy_boxes"])["photos"]
    merged = kernels.load_json(run.canopy_boxes_path(cfg))["photos"]
    out = {}
    for p in photos:
        fid = p["file_id"]
        items = [{"box": it["box"], "box_source": "our_canopy_model", "score": it["conf"], "flags": []} for it in model.get(fid, [])]
        if not items:
            items = [{"box": c["box"], "box_source": c["box_source"], "score": c["score"], "flags": ["from_merged_v2"]}
                     for c in merged.get(fid, {}).get("canopies", [])]
        if not items:
            w, h = p["orig_size"]
            items = [{"box": [0.0, 0.0, float(w), float(h)], "box_source": "whole_photo", "score": None, "flags": ["whole_photo_canopy"]}]
        for i, it in enumerate(items, start=1):
            it["canopy_id"] = f"{fid}_c{i:02d}"
        out[fid] = items
    return out


def owner_canopy(box, canopies: list[dict]) -> str | None:
    """The canopy whose box holds the leaf box centre; several -> the one covering most of the leaf box."""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    holding = [c for c in canopies if c["box"][0] <= cx <= c["box"][2] and c["box"][1] <= cy <= c["box"][3]]
    if not holding:
        return None

    def cover(c):
        b = c["box"]
        return max(0.0, min(box[2], b[2]) - max(box[0], b[0])) * max(0.0, min(box[3], b[3]) - max(box[1], b[1]))
    return max(holding, key=cover)["canopy_id"]


def job(cfg: dict) -> None:
    rdir = run.run_dir(cfg)
    li = cfg["leaf_instances"]
    out = common.REPO_ROOT / li["out_dir"]
    photos = kernels.load_json(rdir / "photos.json")["photos"]
    canopies = canopy_set(cfg, photos)
    leaf_preds = kernels.load_json(common.REPO_ROOT / li["leaf_boxes"])["photos"]
    src = collections.Counter(c["box_source"] for v in canopies.values() for c in v)
    filled = sorted(f for f, v in canopies.items() if v and v[0]["box_source"] != "our_canopy_model")
    run.write_new(out / "canopy_boxes.json", {"label_source": "auto_proposal", "coordinates": "original photo pixels",
                                             "rule": li["canopy_fallback"], "by_source": dict(src), "filled_photos": filled, "photos": canopies})
    leaf_boxes = {p["file_id"]: [{"leaf_id": f"{p['file_id']}_l{i:03d}", "box": it["box"], "conf": it["conf"]}
                                 for i, it in enumerate(leaf_preds.get(p["file_id"], []), start=1)] for p in photos}
    ds = rdir / "kaggle" / "ds_leafbox_samjob"
    ds.mkdir(parents=True, exist_ok=False)
    run.write_new(ds / "leafbox_sam_job.json", {"run_id": cfg["run_id"], "sam": {k: v for k, v in cfg["sam"].items() if not k.startswith("_")},
                                                "multimask_output": li["multimask_output"], "mask_logit_threshold": li["mask_logit_threshold"],
                                                "polygon_tolerance_px": li["polygon_tolerance_px"],
                                                "photos": {f: {"leaf_boxes": b} for f, b in leaf_boxes.items()}})
    shutil.copyfile(common.REPO_ROOT / "phone_analysis" / "foliage_draft" / "instance_core.py", ds / "instance_core.py")
    tag = cfg["run_id"].split("_")[0]
    ds_id = kernels.write_dataset_meta(ds, cfg, f"hfc-fd-leafbox-samjob-{tag}")
    user = cfg["kaggle"]["username"]
    kdir = rdir / "kaggle" / "k_sam_leafbox"
    run.write_new(kdir / "kernel.py", (kernels.KERNEL_DIR / "sam_leafbox_kernel.py").read_text(encoding="utf-8"), text=True)
    run.write_new(kdir / "kernel-metadata.json", {
        "id": f"{user}/hfc-fd-sam-leafbox-{tag}", "title": f"hfc-fd-sam-leafbox-{tag}", "code_file": "kernel.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_tpu": False, "enable_internet": True,
        "dataset_sources": [f"{user}/hfc-fd-photos-{tag}", f"{user}/hfc-fd-samjob-{tag}-v2", ds_id], "kernel_sources": [],
        "competition_sources": [], "model_sources": [], "machine_shape": cfg["kaggle"]["machine_shape"]})
    n = sum(len(b) for b in leaf_boxes.values())
    run.log(cfg, "leaf instances job: canopy set + SAM box-prompt job", f"canopies {dict(src)} (filled photos {len(filled)}); leaf boxes {n} in {len(leaf_boxes)} photos")
    print(json.dumps({"canopies": dict(src), "filled_photos": len(filled), "leaf_boxes": n}))


def post(cfg: dict) -> None:
    rdir = run.run_dir(cfg)
    li = cfg["leaf_instances"]
    out = common.REPO_ROOT / li["out_dir"]
    config = common.load(common.REPO_ROOT / "config" / "config.json")
    params = leaf_filter.clean_params(config)
    photos = {p["file_id"]: p for p in kernels.load_json(rdir / "photos.json")["photos"]}
    canopies = kernels.load_json(out / "canopy_boxes.json")["photos"]
    job_doc = kernels.load_json(rdir / "kaggle" / "ds_leafbox_samjob" / "leafbox_sam_job.json")["photos"]
    flags_count, totals, mismatch = collections.Counter(), collections.Counter(), []
    for fid, photo in sorted(photos.items()):
        doc = kernels.load_json(rdir / "outputs" / "sam_leafbox" / "instances" / f"{fid}.json")
        boxes = job_doc[fid]["leaf_boxes"]
        if len(doc["records"]) != len(boxes) or [r["leaf_id"] for r in doc["records"]] != [b["leaf_id"] for b in boxes]:
            mismatch.append(fid)
        size = tuple(photo["orig_size"])
        s2 = photo["scale"] ** 2
        leaves = []
        for r in doc["records"]:
            flags = []
            rec = {"leaf_id": r["leaf_id"], "box": r["box"], "box_conf": r["box_conf"], "sam_score": r["sam_score"],
                   "negative_points": r["negative_points"], "canopy_id": owner_canopy(r["box"], canopies[fid])}
            if rec["canopy_id"] is None:
                flags.append("no_canopy")
            if r["sam_score"] < li["low_sam_score"]:
                flags.append("low_sam_score")
            if r["own_px_work"] and 1 - r["resolved_px_work"] / r["own_px_work"] > li["lost_to_overlap_share"]:
                flags.append("lost_to_overlap")
            if r["resolved_px_work"] and r["dropped_px_work"] / r["resolved_px_work"] > li["dropped_parts_share"]:
                flags.append("dropped_parts")
            if not r["polygons"]:
                flags.append("empty_mask")
                leaves.append({**rec, "polygons": [], "raw_area_px": 0, "clean_area_px": 0, "flags": flags})
                continue
            cleaned, offset, info = leaf_filter.clean_instance(r["polygons"], size, params)
            polys = masks.mask_to_polygons(cleaned, li["polygon_tolerance_px"], 0.0, offset)
            if len(polys) > 1:
                flags.append("split_by_opening")
                polys = polys[:1]
            if not polys:
                flags.append("empty_after_cleanup")
            raw, clean = info["raw_area_px"], info["clean_area_px"]
            if raw and abs(clean - raw) / raw > params["cleanup_change_share"]:
                flags.append("cleanup_change_large")
            if masks.touches_border(cleaned, offset, size):
                flags.append("touches_photo_border")
            bx = r["box"]
            inside = cleaned[max(0, int(bx[1]) - offset[1]):max(0, int(np.ceil(bx[3])) - offset[1]),
                             max(0, int(bx[0]) - offset[0]):max(0, int(np.ceil(bx[2])) - offset[0])].sum()
            if clean and 1 - inside / clean > li["outside_box_share"]:
                flags.append("extends_outside_box")
            leaves.append({**rec, "polygons": polys, "raw_area_px": raw, "clean_area_px": clean,
                           "open_px": info["open_px"], "close_px": info["close_px"], "own_area_work_px": r["own_px_work"],
                           "approx_area_from_work_px": round(r["kept_px_work"] / s2), "flags": flags})
        for leaf in leaves:
            flags_count.update(leaf["flags"])
            totals["masks"] += 1
            totals["flagged"] += bool(leaf["flags"])
        totals["boxes"] += len(boxes)
        run.write_new(out / "leaf_instances" / f"{fid}.json", {"file_id": fid, "stem": photo["stem"], "label_source": "auto_proposal",
                                                              "model": "SAM 2.1 base+ (public, untuned) in leaf_box_detector_v14 v1 boxes",
                                                              "coordinates": "original photo pixels", "canopies": canopies[fid], "leaves": leaves})
    summary = {**totals, "box_count_equals_mask_count": not mismatch and totals["boxes"] == totals["masks"], "mismatch_photos": mismatch,
               "flags": dict(flags_count), "photos": len(photos)}
    run.write_new(out / "summary.json", summary)
    run.log(cfg, "leaf instances post (Step 3 clean-up per leaf, flags, canopy)", json.dumps(summary))
    print(json.dumps(summary))
    if mismatch or totals["boxes"] != totals["masks"]:
        raise SystemExit(f"box count != mask count in {mismatch}")


if __name__ == "__main__":
    {"job": job, "post": post}[sys.argv[1]](run.load())
