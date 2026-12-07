"""Section 1, step 1 jobs: canopy training set from the v14 export (canopy only), match list, and three kernels:
`canopy_cv` (5 folds, fold mAP50), `canopy_final` (all 175 images, predictions on the 267 work photos) and
`zero_shot` (Grounding DINO on the 267 photos; used only where step 1 gives no box).

Use: python -m phone_analysis.foliage_draft.canopy_job
"""

import json

from PIL import Image, ImageOps

from phone_analysis.foliage_draft import canopy_v14, kernels, phash, run


def main() -> None:
    cfg = run.load()
    rdir = run.run_dir(cfg)
    photos = kernels.load_json(rdir / "photos.json")["photos"]
    export = canopy_v14.load(cfg)
    if export is None:
        run.log(cfg, "canopy_job: v14 export folder missing", "fallback (zero-shot) for every photo")
        print(json.dumps({"tool": "canopy_job", "export": None}))
        return
    det = cfg["canopy"]["detector_model"]
    hash_size = cfg["near_duplicate"]["hash_size"]
    ds = rdir / "kaggle" / "ds_canopy"
    ds.mkdir(parents=True, exist_ok=False)
    hashes_rf, entries, names = {}, [], []
    for index, img in enumerate(export["images"]):
        with Image.open(export["folder"] / img["file"]) as image:
            image.load()
            image = ImageOps.exif_transpose(image).convert("RGB")
        hashes_rf[img["file"]] = phash.dhash(image, hash_size)
        name = f"rf{index:03d}_{img['stem']}"
        img["name"] = name
        kernels.shrink_save(image, ds / f"{name}.jpg", det["dataset_long_side_px"])
        run.write_new(ds / f"{name}.txt", "\n".join(canopy_v14.yolo_lines(img)) + ("\n" if img["boxes"] else ""), text=True)
        entries.append(kernels.manifest_entry(ds, name))
        names.append(name)
    hashes_ours = {}
    for p in photos:
        with Image.open(rdir / "kaggle" / "ds_photos" / "images" / f"{p['file_id']}.jpg") as image:
            hashes_ours[p["file_id"]] = phash.dhash(image, hash_size)
    matches = canopy_v14.match(export, photos, hashes_rf, hashes_ours, cfg["canopy"]["v14"]["match_max_dhash_distance"])
    for row, img in zip(matches, export["images"]):
        row.update(name=img["name"], boxes=len(img["boxes"]), degenerate_dropped=len(img["dropped_boxes"]),
                   roboflow_size=[img["width"], img["height"]])
    folds = canopy_v14.folds(names, det["folds"]["k"], det["folds"]["seed"])
    train_args = {"imgsz": det["imgsz"], "epochs": det["epochs"], "patience": det["patience"], "seed": det["seed"],
                  "deterministic": True, "amp": True, "workers": 4, **det["augment"]}
    kernels.write_train_manifest(ds, {"model_name": "canopy_detector_v14", "task": "detect", "classes": ["canopy"],
                                      "label_source": "human_roboflow_v14", "base_weights": det["base_weights"],
                                      "ultralytics_pip": det["ultralytics_pip"], "train_args": train_args,
                                      "predict_args": {"conf": det["conf"], "iou": det["iou"], "max_det": det["max_det"]},
                                      "folds": folds, "images": entries,
                                      "note": "canopy annotations only (other classes dropped); degenerate boxes dropped"})
    tag = cfg["run_id"].split("_")[0]
    ds_id = kernels.write_dataset_meta(ds, cfg, f"hfc-fd-canopy-v14-{tag}")
    photos_id = f"{cfg['kaggle']['username']}/hfc-fd-photos-{tag}"
    base = {"MODEL": "canopy_detector_v14", "BATCH": det["batch"], "EXTRA_VAL": []}
    k_cv = kernels.write_kernel(rdir / "kaggle" / "k_canopy_cv", cfg, f"hfc-fd-canopy-cv-{tag}", "train_kernel.py",
                                {**base, "FOLDS": [f["fold"] for f in folds], "FINAL": False}, [ds_id])
    k_final = kernels.write_kernel(rdir / "kaggle" / "k_canopy_final", cfg, f"hfc-fd-canopy-final-{tag}", "train_kernel.py",
                                   {**base, "FOLDS": [], "FINAL": True}, [ds_id, photos_id])
    detect_code = (kernels.KERNEL_DIR / "detect_kernel.py").read_text(encoding="utf-8")
    zdir = rdir / "kaggle" / "k_zero_shot"
    run.write_new(zdir / "kernel.py", detect_code, text=True)
    run.write_new(zdir / "kernel-metadata.json", {
        "id": f"{cfg['kaggle']['username']}/hfc-fd-zero-shot-{tag}", "title": f"hfc-fd-zero-shot-{tag}", "code_file": "kernel.py",
        "language": "python", "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_tpu": False,
        "enable_internet": True, "dataset_sources": [photos_id], "kernel_sources": [], "competition_sources": [], "model_sources": [],
        "machine_shape": cfg["kaggle"]["machine_shape"]})
    run.write_new(rdir / "canopy_v14_match.json", {"counts": export["counts"], "expected": cfg["canopy"]["v14"]["expected"],
                                                   "pass_rule": cfg["canopy"]["v14"]["pass_rule"], "matches": matches, "folds": folds})
    seen = sum(1 for m in matches if m["file_id"])
    run.log(cfg, "canopy_job: v14 canopy-only dataset + match list + 3 kernel folders",
            f"{len(names)} images, {sum(len(i['boxes']) for i in export['images'])} canopy boxes kept, "
            f"{export['counts']['canopy_degenerate']} degenerate dropped, {export['counts']['other_classes_dropped']} other-class boxes dropped; "
            f"matched to our 267: {seen} (seen_by_canopy_model)")
    print(json.dumps({"tool": "canopy_job", "images": len(names), "seen": seen, "kernels": [k_cv, k_final], "dataset": ds_id}))


if __name__ == "__main__":
    main()
