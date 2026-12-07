"""Leaf BOX detector on the owner's v14 human labels (owner direction change 2026-11-24).

leaf + old + shoot -> one class `leaf` (stage kept as an attribute); pot dropped; no Roboflow call.
Folds: the canopy detector's folds (same names, same seed), checked so that duplicate images inside v14 sit in
one fold. Builds runs/<run_id>/kaggle/ds_leafbox + k_leafbox_cv + k_leafbox_final.

Use: python -m phone_analysis.foliage_draft.leafbox_v14
"""

import collections
import json

from PIL import Image, ImageOps

from phone_analysis.foliage_draft import canopy_v14, kernels, phash, run


def load_leaf_boxes(cfg: dict, export: dict) -> dict:
    """{v14 file: [{"box": [x1, y1, x2, y2], "stage": "leaf" | "old" | "shoot"}]} and counts per class before the merge."""
    lb = cfg["leaf_box_model"]
    out, counts = {}, collections.Counter()
    for split in canopy_v14.SPLITS:
        path = export["folder"] / split / "_annotations.coco.json"
        if not path.is_file():
            continue
        coco = json.loads(path.read_text(encoding="utf-8"))
        names = {c["id"]: c["name"] for c in coco["categories"]}
        files = {img["id"]: f"{split}/{img['file_name']}" for img in coco["images"]}
        for f in files.values():
            out.setdefault(f, [])
        for ann in coco["annotations"]:
            cls = names[ann["category_id"]]
            if cls in lb["dropped_classes"]:
                counts[f"dropped_{cls}"] += 1
                continue
            if cls not in lb["classes_merged"]:
                continue
            counts[cls] += 1
            x, y, w, h = ann["bbox"]
            if w < lb["min_box_side_px"] or h < lb["min_box_side_px"]:
                counts[f"degenerate_{cls}"] += 1
                continue
            out[files[ann["image_id"]]].append({"box": [x, y, x + w, y + h], "stage": cls})
    return {"boxes": out, "counts": dict(counts)}


def yolo_lines(boxes: list[dict], width: int, height: int) -> list[str]:
    return [f"0 {(b['box'][0] + b['box'][2]) / 2 / width:.6f} {(b['box'][1] + b['box'][3]) / 2 / height:.6f} "
            f"{(b['box'][2] - b['box'][0]) / width:.6f} {(b['box'][3] - b['box'][1]) / height:.6f}" for b in boxes]


def duplicate_groups(hashes: dict, matches: list[dict], max_distance: int) -> list[list[str]]:
    """Groups of v14 images that are the same photo: dHash distance <= max_distance, or matched to the same photo of ours."""
    parent = {k: k for k in hashes}

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    keys = sorted(hashes)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if phash.distance(hashes[a], hashes[b]) <= max_distance:
                parent[find(a)] = find(b)
    by_fid = collections.defaultdict(list)
    for m in matches:
        if m["file_id"]:
            by_fid[m["file_id"]].append(m["name"])
    for names in by_fid.values():
        for other in names[1:]:
            parent[find(other)] = find(names[0])
    groups = collections.defaultdict(list)
    for k in keys:
        groups[find(k)].append(k)
    return sorted(sorted(g) for g in groups.values() if len(g) > 1)


def group_folds(folds: list[dict], groups: list[list[str]]) -> list[dict]:
    """The given folds with every duplicate group moved into the fold of its first member (nothing moves when a group
    is already in one fold)."""
    fold_of = {n: f["fold"] for f in folds for n in f["val"]}
    for group in groups:
        for name in group[1:]:
            fold_of[name] = fold_of[group[0]]
    names = sorted(fold_of)
    return [{"fold": f["fold"], "val": sorted(n for n in names if fold_of[n] == f["fold"]),
             "train": sorted(n for n in names if fold_of[n] != f["fold"])} for f in folds]


def main() -> None:
    cfg = run.load()
    rdir = run.run_dir(cfg)
    lb = cfg["leaf_box_model"]
    export = canopy_v14.load(cfg)
    match = kernels.load_json(rdir / "canopy_v14_match.json")
    name_of = {m["roboflow_file"]: m["name"] for m in match["matches"]}
    leaf = load_leaf_boxes(cfg, export)
    ds = rdir / "kaggle" / "ds_leafbox"
    ds.mkdir(parents=True, exist_ok=False)
    hashes, entries, attributes = {}, [], {}
    for img in export["images"]:
        name = name_of[img["file"]]
        with Image.open(export["folder"] / img["file"]) as image:
            image.load()
            image = ImageOps.exif_transpose(image).convert("RGB")
        hashes[name] = phash.dhash(image, cfg["near_duplicate"]["hash_size"])
        kernels.shrink_save(image, ds / f"{name}.jpg", lb["dataset_long_side_px"])
        boxes = leaf["boxes"][img["file"]]
        lines = yolo_lines(boxes, img["width"], img["height"])
        run.write_new(ds / f"{name}.txt", "\n".join(lines) + ("\n" if lines else ""), text=True)
        attributes[name] = [b["stage"] for b in boxes]
        entries.append(kernels.manifest_entry(ds, name))
    groups = duplicate_groups(hashes, match["matches"], cfg["near_duplicate"]["max_distance"])
    folds = group_folds(match["folds"], groups)
    moved = sum(1 for a, b in zip(folds, match["folds"]) if a["val"] != b["val"])
    train_args = {"imgsz": lb["imgsz"], "epochs": lb["epochs"], "patience": lb["patience"], "seed": lb["seed"],
                  "deterministic": True, "amp": True, "workers": 4, **lb["augment"]}
    kernels.write_train_manifest(ds, {"model_name": "leaf_box_detector_v14", "task": "detect", "classes": [lb["class_name"]],
                                      "label_source": "human_roboflow_v14", "base_weights": lb["base_weights"],
                                      "ultralytics_pip": lb["ultralytics_pip"], "train_args": train_args,
                                      "predict_args": {"conf": lb["conf"], "iou": lb["iou"], "max_det": lb["max_det"]},
                                      "folds": folds, "images": entries,
                                      "note": "leaf + old + shoot merged into `leaf`; stage per box in leafbox_attributes.json; pot dropped"})
    run.write_new(ds / "leafbox_attributes.json", {"order": "same as the label lines of <name>.txt", "stage": attributes})
    tag = cfg["run_id"].split("_")[0]
    ds_id = kernels.write_dataset_meta(ds, cfg, f"hfc-fd-leafbox-v14-{tag}")
    photos_id = f"{cfg['kaggle']['username']}/hfc-fd-photos-{tag}"
    base = {"MODEL": "leaf_box_detector_v14", "BATCH": lb["batch"], "EXTRA_VAL": []}
    kernels.write_kernel(rdir / "kaggle" / "k_leafbox_cv", cfg, f"hfc-fd-leafbox-cv-{tag}", "train_kernel.py",
                         {**base, "FOLDS": [f["fold"] for f in folds], "FINAL": False}, [ds_id])
    kernels.write_kernel(rdir / "kaggle" / "k_leafbox_final", cfg, f"hfc-fd-leafbox-final-{tag}", "train_kernel.py",
                         {**base, "FOLDS": [], "FINAL": True}, [ds_id, photos_id])
    per_image = [len(v) for v in leaf["boxes"].values()]
    summary = {"images": len(entries), "counts_before_merge": leaf["counts"], "boxes_kept": sum(per_image),
               "boxes_per_image": {"min": min(per_image), "median": sorted(per_image)[len(per_image) // 2], "max": max(per_image)},
               "duplicate_groups": groups, "images_in_duplicate_groups": sum(len(g) for g in groups),
               "folds_changed_by_grouping": moved, "folds": [{"fold": f["fold"], "train": len(f["train"]), "val": len(f["val"])} for f in folds]}
    run.write_new(rdir / "leafbox_v14_summary.json", summary)
    run.log(cfg, "leaf box dataset (v14 leaf+old+shoot -> leaf) + 2 kernel folders", json.dumps({k: v for k, v in summary.items() if k != "folds"}))
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
