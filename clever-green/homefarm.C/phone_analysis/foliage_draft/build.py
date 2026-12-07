"""Section 5: contracts first, then folds, near-duplicate counts and one flat YOLO-seg dataset + kernel per model.

Use: python -m phone_analysis.foliage_draft.build
"""

import json
from datetime import datetime

import numpy as np
from PIL import Image

from phone_analysis import common, masks
from phone_analysis.foliage_draft import dataset, kernels, phash, run

MODEL_ORDER = ["foliage_combined", "foliage_variegated", "foliage_non_variegated"]  # quota order (prompt 5)


def gather(cfg):
    rdir, ldir = run.run_dir(cfg), run.leaf_dir(cfg)
    photos = {p["file_id"]: p for p in kernels.load_json(rdir / "photos.json")["photos"]}
    boxes = kernels.load_json(run.canopy_boxes_path(cfg))["photos"]
    filtered = kernels.load_json(ldir / "leaf_labels_filtered.json")
    grouped = {r["canopy_id"]: r for r in kernels.load_json(ldir / "canopy_groups.json")["canopies"]}
    per_photo = {}
    for fid, entry in boxes.items():
        verdicts = filtered["photos"].get(fid, {}).get("canopy_verdicts", {})
        canopies = [{**c, "train": bool(verdicts.get(c["canopy_id"], {}).get("train")),
                     "canopy_group": grouped.get(c["canopy_id"], {}).get("canopy_group", "unknown")} for c in entry["canopies"]]
        leaves = {cid: [max(leaf["polygons"], key=masks.polygon_area) for leaf in items if leaf["polygons"]]  # the leaf body (largest part)
                  for cid, items in filtered["photos"].get(fid, {}).get("kept", {}).items()}
        per_photo[fid] = {"canopies": canopies, "leaves": leaves}
    return photos, per_photo, filtered["thresholds"]


def near_duplicates(cfg, photos, folds_by_model):
    rdir = run.run_dir(cfg)
    hashes = {}
    for fid in photos:
        with Image.open(rdir / "kaggle" / "ds_photos" / "images" / f"{fid}.jpg") as image:
            hashes[fid] = phash.dhash(image, cfg["near_duplicate"]["hash_size"])
    ids = sorted(hashes)
    pairs = []
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            d = int(np.count_nonzero(hashes[a] != hashes[b]))
            if d <= cfg["near_duplicate"]["max_distance"]:
                pairs.append((a, b, d))
    out = {"hash": cfg["near_duplicate"], "pairs_total": len(pairs), "pairs": pairs, "per_model": {}}
    for model, folds in folds_by_model.items():
        rows = []
        for f in folds:
            tr, va = set(f["train"]), set(f["val"])
            cross = [p for p in pairs if (p[0] in tr and p[1] in va) or (p[1] in tr and p[0] in va)]
            rows.append({"fold": f["fold"], "val_photos": len(va), "train_val_pairs": len(cross),
                         "val_photos_with_a_near_duplicate_in_train": len({p[0] if p[0] in va else p[1] for p in cross})})
        out["per_model"][model] = rows
    return out


CONTRACT = """# CONTRACT — {model} (draft, label_source = auto_draft)

Written {time}, **before** the dataset was built and before any training of this model. Nothing here is changed after scores are seen.
Run: `{run_id}`. Prompt: CLI_PROMPT_HOMEFARM_C_FOLIAGE_LEAF_SEG_FIRST_RUN_VAR_NONVAR_PLUS_COMBINED_2026-11-23 rev 4.

## What this model is
- {what}
- Training leaves: {leaves}. Mixed photos: {mixed}.
- Classes: 0 `leaf`, 1 `canopy`. **The canopy label is the canopy box drawn as a rectangle polygon** (there is no canopy mask).
- Every label is automatic (`auto_draft`): canopy boxes (section 1), SAM 2.1 masks inside them (section 3), the filter below (section 4), groups from a colour clustering (section 2). The model is a **draft**; its scores measure agreement with automatic labels (`vs_auto_labels`), not accuracy.

## Folds (owner decision 0.1)
- Random 5-fold **by photo**, seed 42, built once over all 267 photos (`runs/{run_id}/folds.json`); this model uses the subset of its photos, so the three models have identical fold lists. Label: `random_photo_split` — near-duplicate shots of the same plant may sit on both sides; scores may be optimistic (near-duplicate counts in `near_duplicates.json`).
- Leak check: the same photo on both sides fails the build.

## Training
- Base weights: `{base}` (public Ultralytics COCO checkpoint). `{pip}`. Kaggle T4, fp16 = Ultralytics AMP (no bf16).
- imgsz {imgsz}, epochs {epochs}, patience {patience} (no early stopping), batch {batch}, seed {seed}, deterministic true. Dataset images stored at long side {ds_px} px.
- Augmentation (Ultralytics, training images only): {augment}. Geometric: flips, rotation, scale, translation, mosaic. Colour jitter `hsv_*` touches training images only; the sRGB work images used for colour values are never changed.
- Per fold: `best.pt` (picked by Ultralytics on that fold's own val photos — optimistic) and `last.pt`; both are scored and reported.

## Metrics (no pass threshold: every gate is `null`)
- Mask AP50 and AP50-95 of class `leaf` vs the automatic labels, per fold, mean and min-max. Canopy class and box AP reported apart.
- Review-queue hint: share of queued masks (in the fold's val photos) that the model now finds (mask IoU >= 0.5 with a prediction, conf >= 0.25). A hint, not a score.
{extra_metrics}- No verdict and no "validated".

## Thresholds of sections 1-4 (all fixed before this contract)
- Section 1 (canopy boxes): `{merge}`; canopy detector: `{detector}`.
- Section 3 (SAM): `{sam}`; clean-up = Step 3 `phone_analysis.masks.clean` with `thresholds.leaf_colour.mask` = `{cleanup}`.
- Section 4 (filter, chosen from this run's histograms, `runs/{run_id}/thresholds_chosen.json`): `{filter}`.
- Section 2 (groups): `{group}`.

## Blackout
- {blackout}
"""


def write_contracts(cfg, thr):
    rdir = run.run_dir(cfg)
    tr = cfg["train"]
    chosen = kernels.load_json(rdir / "thresholds_chosen.json")
    for model in MODEL_ORDER:
        spec = dataset.MODELS[model]
        text = CONTRACT.format(
            model=model, time=datetime.now().astimezone().isoformat(timespec="seconds"), run_id=cfg["run_id"],
            what={"foliage_variegated": "YOLO11-seg for canopies the colour clustering put in `variegated`.",
                  "foliage_non_variegated": "YOLO11-seg for canopies the colour clustering put in `non_variegated`.",
                  "foliage_combined": "YOLO11-seg trained on both groups together (comparison model)."}[model],
            leaves=f"kept automatic leaf masks in training canopies of group(s) {spec['groups']}",
            mixed="the other group's canopies (and `unknown` / dropped canopies) are filled flat and carry no label" if spec["blackout"] else "nothing is filled",
            base=tr["base_weights"], pip=tr["ultralytics_pip"], imgsz=tr["imgsz"], epochs=tr["epochs"], patience=tr["patience"],
            batch=tr["batch"], seed=tr["seed"], ds_px=tr["dataset_long_side_px"], augment=json.dumps(tr["augment"]),
            extra_metrics=("- Also scored on the val photos of `foliage_variegated` and of `foliage_non_variegated` (same images, same labels as those models' val sets), "
                           "so it can be compared with each group model per group.\n" if model == "foliage_combined" else ""),
            merge=json.dumps(cfg["canopy"]["merge"]), detector=json.dumps({k: v for k, v in cfg["canopy"]["detector_model"].items() if k != "_note"}),
            sam=json.dumps({k: v for k, v in cfg["sam"].items() if k != "_note"}),
            cleanup=json.dumps(common.load(common.REPO_ROOT / "config" / "config.json")["thresholds"]["leaf_colour"]["mask"]),
            filter=json.dumps(thr), group=json.dumps({k: v for k, v in cfg["group"].items() if k != "_note"}),
            blackout=(f"Fill RGB {cfg['blackout']['fill_rgb']} over every non-training canopy's box + {cfg['blackout']['canopy_margin_share']} margin and over its kept leaf masks; "
                      f"own labelled leaves (dilated {cfg['blackout']['keep_dilate_px']} px) are never filled." if spec["blackout"] else "None (combined model)."))
        text += f"\nChosen-threshold record: {json.dumps(chosen)}\n"
        run.write_new(rdir / model / "CONTRACT.md", text, text=True)


def main():
    cfg = run.load()
    rdir = run.run_dir(cfg)
    photos, per_photo, thr = gather(cfg)
    write_contracts(cfg, thr)
    run.log(cfg, "contracts written (3 models) before dataset build", "runs/<run_id>/<model>/CONTRACT.md")
    folds = dataset.make_folds(sorted(photos), cfg["folds"]["k"], cfg["folds"]["seed"])
    dataset.check_leak(folds)
    run.write_new(rdir / "folds.json", {"k": cfg["folds"]["k"], "seed": cfg["folds"]["seed"], "unit": "photo", "label": "random_photo_split", "folds": folds})
    tag = cfg["run_id"].split("_")[0]
    tr = cfg["train"]
    folds_by_model, ds_ids, summary = {}, {}, {}
    for model in MODEL_ORDER:
        members = {fid for fid, p in per_photo.items() if dataset.training_canopies(model, p["canopies"])}
        sub = dataset.subset(folds, members)
        dataset.check_leak(sub)
        folds_by_model[model] = sub
        ds = rdir / "kaggle" / f"ds_{model}"
        ds.mkdir(parents=True, exist_ok=False)
        entries, n_leaf, n_canopy, filled = [], 0, 0, 0
        for fid in sorted(members):
            photo = photos[fid]
            plan = dataset.plan_photo(model, per_photo[fid]["canopies"], per_photo[fid]["leaves"], cfg)
            image = np.asarray(Image.open(rdir / "kaggle" / "ds_photos" / "images" / f"{fid}.jpg").convert("RGB"))
            if plan["fill"]:
                s = photo["scale"]
                scaled = lambda polys: [[[x * s, y * s] for x, y in p] for p in polys]  # noqa: E731
                image = dataset.blackout(image, scaled(plan["fill"]), scaled(plan["keep"]), cfg["blackout"]["fill_rgb"], cfg["blackout"]["keep_dilate_px"])
                filled += 1
            kernels.shrink_save(Image.fromarray(image), ds / f"{fid}.jpg", tr["dataset_long_side_px"])
            lines = dataset.yolo_seg_lines(plan["labels"], tuple(photo["orig_size"]))
            n_leaf += sum(line.startswith("0 ") for line in lines)
            n_canopy += sum(line.startswith("1 ") for line in lines)
            run.write_new(ds / f"{fid}.txt", "\n".join(lines) + "\n", text=True)
            entries.append(kernels.manifest_entry(ds, fid))
        train_args = {"imgsz": tr["imgsz"], "epochs": tr["epochs"], "patience": tr["patience"], "seed": tr["seed"],
                      "deterministic": tr["deterministic"], "amp": tr["amp"], "workers": tr["workers"], **tr["augment"]}
        kernels.write_train_manifest(ds, {"model_name": model, "task": "segment", "classes": tr["classes"], "label_source": run.LABEL_SOURCE,
                                          "base_weights": tr["base_weights"], "ultralytics_pip": tr["ultralytics_pip"], "train_args": train_args,
                                          "predict_args": {"conf": 0.25, "iou": 0.7, "max_det": 300}, "folds": sub, "images": entries,
                                          "canopy_label": tr["canopy_label"]})
        ds_ids[model] = kernels.write_dataset_meta(ds, cfg, f"hfc-fd-{model.replace('_', '-')}-{tag}")
        summary[model] = {"photos": len(members), "leaf_labels": n_leaf, "canopy_labels": n_canopy, "photos_with_blackout": filled,
                          "folds": [{"fold": f["fold"], "train": len(f["train"]), "val": len(f["val"])} for f in sub]}
        if len(members) < tr["min_train_photos"]:
            summary[model]["too_few_photos"] = True
    for model in MODEL_ORDER:
        extra = ["foliage_variegated", "foliage_non_variegated"] if model == "foliage_combined" else []
        sources = [ds_ids[model]] + [ds_ids[e] for e in extra]
        kernels.write_kernel(rdir / "kaggle" / f"k_{model}", cfg, f"hfc-fd-{model.replace('_', '-')}-train-{tag}", "train_kernel.py",
                             {"MODEL": model, "FOLDS": [1, 2, 3, 4, 5], "FINAL": False, "BATCH": tr["batch"], "EXTRA_VAL": extra}, sources)
    dup = near_duplicates(cfg, photos, folds_by_model)
    run.write_new(rdir / "near_duplicates.json", dup)
    run.write_new(rdir / "dataset_summary.json", summary)
    run.log(cfg, "datasets + kernels built (3 models)", json.dumps({m: {k: v for k, v in s.items() if k != "folds"} for m, s in summary.items()})
            + f"; near-duplicate pairs (dhash <= {cfg['near_duplicate']['max_distance']}): {dup['pairs_total']}")
    print(json.dumps({"summary": summary, "near_duplicate_pairs": dup["pairs_total"]}))


if __name__ == "__main__":
    main()
