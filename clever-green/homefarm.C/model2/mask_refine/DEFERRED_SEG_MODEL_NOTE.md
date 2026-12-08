# Deferred: reverse attention and PointRend (design note, no code)

Status 2026-12-08: **deferred** (owner decision, CLI addendum 2026-12-08). No downloads, no training, no new dependencies.

## 1. What each needs

| | Reverse attention (e.g. PraNet-style decoder) | PointRend (mask head) |
|---|---|---|
| Model | a trainable segmentation network; the module refines a coarse mask by attending to the region *outside* the current prediction (boundary cues) | a mask head that re-predicts the most uncertain points of a coarse mask at higher resolution |
| Not | YOLO detection; SAM prompting | a stand-alone post-process: it is trained with its backbone |
| Ground truth | human-corrected leaf masks (polygons) | same |
| Compute | training on Kaggle GPU (T4); inference cost on the app CPU must be measured | same |

## 2. Pre-conditions

- **How many masks.** A fair *test* needs about 200 leaves: to see a paired IoU difference of 0.02 when the per-leaf IoU difference has SD about 0.1 (assumed; unknown until masks exist), n ≈ (2.8 × 0.1 / 0.02)² ≈ 196 (80 % power, two-sided 5 %). *Training* needs more on top of that, held out by photo: an estimate of 600–1,000 leaves for training, kept separate from the ~200 test leaves. Both numbers are estimates and are to be re-checked once the first 200 masks give a real SD.
- **Which photos first.** The 20 photos / 197 leaves already listed in `model2/runs/261207_inbox_refine/mask_todo/` (overlapping leaves, small leaves, petiole areas, variegated/silver, box edge). Then add shoots (19 shoots in the 49 single-plant photos are too few) and more small leaves.
- **Workflow.** The test set starts from the owner boxes (placeholders, not SAM) so it is not anchored to any setting. For the *training* set, start from the refined SAM masks (`refine_json/`, the setting the owner picks) in the same label page, and correct them: faster, and the anchoring does not matter for training.

## 3. Candidate implementations (licences checked 2026-12-08)

| Candidate | Licence | In-box crops? |
|---|---|---|
| PointRend in detectron2 (`facebookresearch/detectron2`, `projects/PointRend`) | Apache License 2.0 (repo LICENSE file) | Yes, by design: it works on per-instance box-cropped features. Our YOLO boxes could be given as fixed proposals. detectron2 has no official Windows wheels: a Kaggle-only setup is likely. |
| PraNet (`DengPingFan/PraNet`) | **Research and education only**; commercial use needs permission (README; no LICENSE file) | Takes a whole image; feeding a box crop works in principle (fixed input size, crop + resize). |
| Polyp-PVT (`DengPingFan/Polyp-PVT`, PraNet successor) | Same research-only wording | Same as PraNet. |
| Own reverse-attention block on an Apache/MIT backbone (e.g. torchvision) | the backbone's licence; the block is a few lines from the paper | Yes (crop input). |

Licences say which code can ship in the app. PraNet and Polyp-PVT do not qualify unless permission is obtained.

## 4. Trigger to start

Look at these after T3 tiled detection and in-box SAM refinement are in place, on the human-mask test set:

- small-leaf matched rate (now 0.477 at baseline, proxy, 86 small leaves) and shoot matched rate (now 0.316, 19 shoots)
- mask IoU and boundary F-score against human masks, per category (overlap, petiole, variegated)
- share of leaves withheld by `mask_min_solidity` 0.43 (now 13.1 % at baseline)
- edge-band ΔE2000 change, p90, between the chosen setting and the human mask

The owner sets the trigger values. This note does not.
