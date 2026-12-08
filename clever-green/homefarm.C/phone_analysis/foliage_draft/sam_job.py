"""Section 1 merge + section 3 job: final canopy boxes for the 267 photos, then the SAM-in-boxes Kaggle job.

Inputs: runs/<run_id>/outputs/canopy_final/final/predictions_photos.json (our canopy model), the v14 match list
(human boxes for seen photos), data/roboflow/canopy_boxes.json (located), and, when it exists,
runs/<run_id>/outputs/zero_shot/detections.json (fallback; used only for photos without a step-1 box).
Writes data/labels/foliage_canopy_boxes/auto/<run_id>/canopy_boxes.json (+ zero_shot_all.json, every zero-shot
box kept as a proposal) and runs/<run_id>/kaggle/ds_samjob/ + k_sam/.

Use: python -m phone_analysis.foliage_draft.sam_job
"""

import collections
import json
import shutil

from phone_analysis import common
from phone_analysis.foliage_draft import boxes, canopy_v14, kernels, run

SAM2_PKG = common.REPO_ROOT.parents[2] / "Tomato 3D phenotyping analysis" / "build" / "sam_trial_20260919" / "vendor" / "sam2" / "sam2"


def step1_boxes(cfg: dict, photos: list[dict], rdir) -> tuple[dict, dict]:
    """-> ({file_id: [box entries]}, {file_id: "human_roboflow_v14" | "our_canopy_model" | ...})."""
    preds_path = rdir / "outputs" / "canopy_final" / "final" / "predictions_photos.json"
    preds = kernels.load_json(preds_path)["photos"] if preds_path.is_file() else {}
    match = kernels.load_json(rdir / "canopy_v14_match.json")
    export = canopy_v14.load(cfg)
    by_name = {img["file"]: img for img in export["images"]} if export else {}
    seen = {}
    for row in match["matches"]:
        if row["file_id"] and row["file_id"] not in seen:  # the first match wins (a photo exported twice: ph0169)
            seen[row["file_id"]] = row
    out, how = {}, {}
    for photo in photos:
        fid = photo["file_id"]
        if cfg["canopy"]["v14"]["human_boxes_for_seen_photos"] and fid in seen and seen[fid]["roboflow_file"] in by_name:
            human = canopy_v14.human_boxes(by_name[seen[fid]["roboflow_file"]], photo)
            if human:
                out[fid] = [boxes._entry(b, "human_roboflow_v14", None, roboflow_file=seen[fid]["roboflow_file"]) for b in human]
                how[fid] = "human_roboflow_v14"
                continue
            how[fid] = "seen_but_no_usable_human_box"
        items = [boxes._entry(it["box"], "our_canopy_model", it["conf"]) for it in preds.get(fid, [])]
        if items:
            out[fid] = items
            how.setdefault(fid, "our_canopy_model")
        else:
            how.setdefault(fid, "none")
    return out, how


def main() -> None:
    cfg = run.load()
    rdir = run.run_dir(cfg)
    photos = kernels.load_json(rdir / "photos.json")["photos"]
    step1, how = step1_boxes(cfg, photos, rdir)
    zs_path = rdir / "outputs" / "zero_shot" / "detections.json"
    zero = boxes.zero_shot_entries(kernels.load_json(zs_path)) if zs_path.is_file() else {}
    built = boxes.build(cfg, photos, step1, zero)
    seen = {r["file_id"] for r in kernels.load_json(rdir / "canopy_v14_match.json")["matches"] if r["file_id"]}
    for fid, entry in built.items():
        entry["seen_by_canopy_model"] = fid in seen
        entry["step1_source"] = how.get(fid)
    counts = collections.Counter(c["box_source"] for e in built.values() for c in e["canopies"])
    summary = {"photos": len(built), "canopies": sum(len(e["canopies"]) for e in built.values()), "by_source": dict(counts),
               "photos_without_canopy": sorted(f for f, e in built.items() if not e["canopies"]),
               "fallback_used": sum(e["fallback_used"] for e in built.values()),
               "review_only_located_nested": sum(len(e.get("review_only", [])) for e in built.values()),
               "review_located_mismatch": sorted(f for f, e in built.items() if e["review_located_mismatch"]),
               "seen_by_canopy_model": sum(e["seen_by_canopy_model"] for e in built.values()),
               "step1_source": dict(collections.Counter(how.values())), "zero_shot_ran": zs_path.is_file()}
    out_dir = run.canopy_dir(cfg)
    run.write_new(run.canopy_boxes_path(cfg), {"run_id": cfg["run_id"], "label_source": run.LABEL_SOURCE,
                                                 "coordinates": "original photo pixels, EXIF orientation applied",
                                                 "merge": cfg["canopy"]["merge"], "summary": summary, "photos": built})
    if zero:
        run.write_new(out_dir / f"zero_shot_all{run.tag(cfg)}.json", {"label_source": run.LABEL_SOURCE, "box_source": "zero_shot",
                                                      "note": "every zero-shot box, kept as a proposal; merged only where step 1 had none",
                                                      "photos": zero})
    # the SAM job
    ds = rdir / "kaggle" / f"ds_samjob{run.tag(cfg)}"
    ds.mkdir(parents=True, exist_ok=False)
    job = {"run_id": cfg["run_id"], "sam": {**cfg["sam"]},
           "photos": {fid: {"canopies": [{"canopy_id": c["canopy_id"], "box": c["box"]} for c in e["canopies"]]}
                      for fid, e in built.items() if e["canopies"]}}
    run.write_new(ds / "sam_job.json", job)
    shutil.copyfile(common.REPO_ROOT / "phone_analysis" / "masks.py", ds / "masks.py")
    shutil.copytree(SAM2_PKG, ds / "sam2", ignore=shutil.ignore_patterns("__pycache__", "*.so", "*.pyd"))
    run.write_new(ds / "CREDIT.txt", "sam2/: the SAM 2 package (facebookresearch/sam2, Apache-2.0), copied read-only from "
                  "Tomato 3D build/sam_trial_20260919/vendor/sam2. masks.py: homefarm.C phone_analysis/masks.py.\n", text=True)
    tag = cfg["run_id"].split("_")[0] + run.tag(cfg).replace("_", "-")
    ds_id = kernels.write_dataset_meta(ds, cfg, f"hfc-fd-samjob-{tag}")
    photos_id = f"{cfg['kaggle']['username']}/hfc-fd-photos-{cfg['run_id'].split('_')[0]}"
    kdir = rdir / "kaggle" / f"k_sam{run.tag(cfg)}"
    run.write_new(kdir / "kernel.py", (kernels.KERNEL_DIR / "sam_boxes_kernel.py").read_text(encoding="utf-8"), text=True)
    run.write_new(kdir / "kernel-metadata.json", {
        "id": f"{cfg['kaggle']['username']}/hfc-fd-sam-{tag}", "title": f"hfc-fd-sam-{tag}", "code_file": "kernel.py",
        "language": "python", "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_tpu": False,
        "enable_internet": True, "dataset_sources": [photos_id, ds_id], "kernel_sources": [], "competition_sources": [],
        "model_sources": [], "machine_shape": cfg["kaggle"]["machine_shape"]})
    run.log(cfg, "sam_job: canopy boxes merged and SAM job built", json.dumps({k: v for k, v in summary.items()
                                                                              if k not in ("photos_without_canopy", "review_located_mismatch")}))
    print(json.dumps({"tool": "sam_job", **{k: v for k, v in summary.items() if k != "review_located_mismatch"}}))


if __name__ == "__main__":
    main()
