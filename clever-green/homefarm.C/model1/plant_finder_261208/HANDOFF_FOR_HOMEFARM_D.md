# Hand-over to homefarm.D: plant finder v1 (homefarm.C, 2026-12-08)

For a homefarm.D session. Facts only; nothing in D was changed. Decisions: `homefarm.C/docs/decisions.md` C50, C51, C52.

## 1. What it is
A YOLO11s detector, one class `canopy`, that boxes every plant in a photo. It is step 1 of the C51 flow:
photo -> **plant finder** boxes -> crop per box -> BioCLIP 2 + logistic shape suggestion (C50, auto at score >= 0.5)
-> one measurement model per confirmed shape (today: the v14 canopy / leaf models). Under R1 (§5) the boxes are used
only to find plants and assign slots; size is measured from the W-P photo with v14 canopy.
The existing `canopy_detector_v14` stays as it is (D's `/v1/scan` copy is untouched). The plant finder does not replace it.

## 2. State (2026-12-08)
| item | state |
|---|---|
| training data | Roboflow Universe "Plant detection model" v1 (ahmads-workspace-wguvn/plant-detection-model-0crgt), CC BY 4.0, `commercial_ok = unknown`; 854 photos 640x640, 1,261 boxes, Healthy + Wilted -> `canopy`; no leaks, no invalid boxes. Plus v14 fold-1 train (140 owner Alocasia photos) |
| Kaggle dataset | `dolgfish/hfc-plant-det-v1-canopy-261208` (private) |
| training kernel | `dolgfish/hfc-plant-finder-v1-261208` v1, pushed, **result not read yet** (read only when the owner says "확인") |
| settings | INIT `coco_yolo11s` (owner), MIX_ALOCASIA True, imgsz 1024, 80 epochs, v14 augment args, `last.pt` |
| weights | Kaggle output only, **unregistered**, not in `models/registry.json`, not downloaded |
| Open Images Houseplant | dropped (C52). The box check result stays in `model1/data_plan/BOX_CHECK_REPORT_OI_HOUSEPLANT.md` |

## 3. Interface D can plan against (same as the v14 copy D already serves)
- input: one photo, Ultralytics predict at `imgsz=1024`; v14 predict args `conf 0.25, iou 0.5, max_det 50`
  (whether the plant finder keeps these is not decided).
- output per box: `cls` 0 (`canopy`), `conf`, normalised `xyxy`. Same shape as `canopy_detector_v14`, so D's
  `scan_engine` box handling should fit without a new contract field (not tested).
- box meaning differs from v14: on a 30-photo sample of the new data, 17/30 boxes include the pot, 5 whole plant
  without pot, 7 part of a plant, 1 several plants. v14 canopy boxes exclude the pot. Expect plant finder boxes to
  be larger (pot included) on shelf photos.
- the new data is mostly single large plants (median box = 62 % of the photo), unlike shelf photos.

## 4. What the kernel will report (when read)
mAP50 / mAP50-95 for the new model vs v14 on: (a) new test split, (b) v14 fold-1 val (35 photos, unseen by both),
(c) shelf photos (>= 2 human canopy boxes; 116 by v14 labels, docs say 123): found / merged / split / count error,
on the 19 unseen fold-1 shelf photos and on all 116 (partly seen in training).
Output file: `result_plant_finder_v1.json` in the kernel output.

## 5. Decided (R1, 2026-12-08: D95–D98, C53, `homefarm.C/docs/handoff_r1_realign_2026-12-08.md`)
- O11 = (c): plant finder behind a switch, **default v14**. The switch is not built yet.
- Plant finder boxes are only for finding plants and assigning slots in W-S. **Size comes only from the W-P v14
  canopy**, so the pot-in-box difference (§3) does not reach any measured size.
- Licence: record `licence` / `dataset_licence` / `commercial_ok` only (`docs/model_list.md` §11); use stays
  non-commercial; `commercial_ok = yes` only where the licence text allows it, else `unknown`. No judgement.

## 6. Still open for the owner
- conf / iou thresholds for the plant finder (until decided: the v14 values above, as named placeholders);
- registering the weights and copying them to D (D's M1 copy + sha256 check would apply).

## 7. Files
`homefarm.C/model1/plant_finder_261208/`: `prepare_plant_det_v1.py` (inventory, remap, sheet), `make_notebook.py`
-> `train_plant_finder_v1.ipynb` + `kernel-metadata.json`, `inventory.json`, `class_map.csv`, `leaks.csv`, `sheet_30.csv`.
