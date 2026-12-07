# Leaf/canopy overlap post-processing

## Pipeline and integration

Roboflow detection → existing foreground/RGB/HSV/Lab extraction → conservative
leaf duplicate analysis → spatial/color canopy association → plant grouping.
`EnhancedDetector` extracts features; `main.detect_boxes` also enriches unwrapped
providers when enabled. Resized workflow coordinates are mapped to original image
pixels for sampling using `sqrt(original_image_area / detector_area)`; returned
box geometry is unchanged. This follows the existing same-aspect-ratio resize
contract; crop/pad or nonuniform resize metadata is not available. Features survive `warp_box` for calibrated/multi-photo
scans. No repeated IoU-only leaf suppression remains. Cross-photo pot-anchor
reconciliation retains its old behavior; canopies never enter that suppression.

The detector class is preserved. Existing stage and size helpers remain available,
but the overlap path does not run stage refinement or change size estimation.
`enrich_boxes(..., refine_stage=True)` is an explicit opt-in for legacy callers.

## Duplicate score

All geometry comes from coordinates, not potentially stale `area` metadata.

- `d`: center distance / square root of the smaller box area.
- Width, height, area similarities: min / max for each; `s` is their minimum.
- `H`, `R`: HSV/RGB histogram intersection, averaged over three normalized channels.
- `L`: Euclidean CIELAB distance (Delta E 76); `C = .4 H + .35 R + .25 exp(-L/20)`.
- `M`: min / max foreground occupancy (`mask_ratio`). This is mask occupancy
  evidence, not instance-mask IoU.
- `G = .4 IoU + .3 max(0, 1-d) + .3 s`.
- `duplicate_score = .7 G + .25 C + .05 M`.

Removal requires **every** configured geometry/color/mask gate and the final score
gate to pass. Confidence ranks survivors, rather than increasing evidence that two
boxes describe the same object. Different stage labels do not prevent duplicate
matching. Stable input order breaks confidence ties; output order is preserved.
Missing/invalid color or a fallback mask always keeps both boxes, even with IoU=1.

## Leaf → canopy score

Candidates contain the center, intersect the leaf box, or lie within
`CANOPY_MARGIN × sqrt(leaf area)` of its center. Ineligible candidates cannot win
through color alone. Nested canopies remain candidates; inner-canopy ownership is
no longer forced.

- `q`: leaf intersection area / leaf area.
- `b = max(0, 1 - distance(center, canopy boundary)/sqrt(leaf area))`; inside = 1.
- `u,v`: leaf center relative to canopy width/height.
- `d = hypot(u-.5, v-.5)/sqrt(.5)` (0 at center, 1 at a corner).
- `S = .25 b + .5 q + .25 max(0, 1-d)`.
- `association_score = (spatial_weight × S + color_weight × C) / weight_sum`.

Defaults use 70% spatial and 30% color. If any spatially eligible candidate lacks
reliable color, ALL candidates for that leaf use spatial-only scores so missing
evidence cannot inflate a candidate's rank. Ineligible candidates do not affect
this fallback. If both weights are zero, use spatial-only scores. Highest eligible score above the minimum wins; ties use input
canopy order. Each associated leaf receives `assigned_canopy_id` and
`association_score`; rejected leaves receive null/0 and use existing stray grouping.
IDs identify detections within this scan, not persistent plant identity. These
fields are available on intermediate detection dictionaries and in debug output;
this change does not add persistent leaf DB fields or an API response schema.

**These scores advise; they do not decide.** `main._canopy_owner()` keeps the
validated rule — a leaf whose centre sits inside a canopy belongs to the
innermost such canopy — and the score from `associate_leaf()` is recorded on the
leaf as `assoc_advice`, with `assoc_disagrees` set when the two differ. Nothing
in this module changes a detection's `cls`, its canopy assignment, or which
canopies survive; `main.py` owns those. The disagreement flag exists so that once
labelled data is available you can count which rule was right and change it on
evidence. Empty-canopy filtering by confidence and leaf touch therefore still
applies to every empty canopy, overlapping or isolated. Canopy duplicates are not
automatically merged.

## Runtime configuration

Values are read at call time; invalid/non-finite values fall back to defaults.
Thresholds in [0,1] are clamped. The formulas above define the component mixture;
the overall association weights and individual decision gates are configurable.

| Environment variable | Default | Meaning |
|---|---:|---|
| LEAF_DUP_IOU | .8 | Minimum box IoU |
| LEAF_DUP_CENTER_FRAC | .08 | Maximum normalized center distance |
| LEAF_DUP_SIZE_SIM | .85 | Minimum width/height/area similarity |
| LEAF_DUP_HIST_SIM | .9 | Minimum HSV histogram similarity (renamed: `LEAF_DUP_COLOR_SIM` is main.py's Lab-scale threshold, 0.55) |
| LEAF_DUP_RGB_SIM | .85 | Minimum RGB histogram similarity |
| LEAF_DUP_LAB_MAX | 10 | Maximum Lab distance |
| LEAF_DUP_MASK_SIM | .8 | Minimum mask occupancy similarity |
| LEAF_DUP_SCORE | .88 | Minimum combined duplicate score |
| COLOR_LAB_SCALE | 20 | Lab similarity exponential scale |
| ASSOC_SPATIAL_WEIGHT | .7 | Spatial association weight |
| ASSOC_COLOR_WEIGHT | .3 | Color association weight (0 disables) |
| ASSOC_MIN_SCORE | .2 | Minimum accepted association score |
| CANOPY_MARGIN | .5 | Boundary candidate reach / leaf span |
| OVERLAP_DEBUG | 0 | Emit evaluated pair/association JSON log records |
| ENABLE_COLOR_POSTPROCESS | 1 | Feature extraction; disabling keeps leaves when evidence is missing |
| COLOR_SAMPLE_MAX | 96 | Maximum foreground sample side |
| MASK_BG_DELTA / MASK_EXG_MIN / MASK_SAT_MIN | 42 / 8 / .12 | Existing mask parameters |

Existing `CANOPY_EMPTY_CONF=.6` and `CANOPY_TOUCH=.05` govern isolated empty groups (startup settings).

PowerShell example:

```powershell
$env:OVERLAP_DEBUG='1'
$env:ASSOC_SPATIAL_WEIGHT='0.7'
$env:ASSOC_COLOR_WEIGHT='0.3'
python -m uvicorn main:app
```

JSON records use logger `analysis.vision_postprocess`. Duplicate records include
pair IDs, IoU, center distance, size similarities, RGB/HSV similarity, Lab distance,
mask evidence, both confidences, score, effective thresholds, failed gates and
`DUPLICATE`/`KEEP BOTH` decision.
Association records include every valid candidate's spatial/color/final scores,
relative position, raw/normalized center distance, eligibility, effective weights,
color fallback reason, minimum score and final assigned ID. Greedy duplicate analysis
stops comparing a removed leaf after finding its survivor; it does not emit all
combinatorial pairs. No global per-request state or image uploads are needed.

Programmatic diagnostics can be saved without logging:

```python
import json
from analysis.vision_postprocess import color_aware_dedupe, associate_leaf
records = []
kept = color_aware_dedupe(enriched_boxes, diagnostics=records)
associate_leaf(leaf, canopies, diagnostics=records)
with open('overlap-debug.json', 'w', encoding='utf-8') as f:
    json.dump(records, f, indent=2, allow_nan=False)
```

## Validation and limits

Run tests from `alocasia-farm/` (the existing app resolves `static/` from cwd):

```powershell
python -m pytest -q --disable-warnings --tb=short
```

Added 24 synthetic tests covering A–E, foreground/background separation, unreliable
masks, shape differences, runtime thresholds, JSON diagnostics, provider integration,
class preservation, scale invariance, cross-photo behavior and invalid boxes.
Additional regressions cover resized detector sampling, mixed color availability,
empty overlapping canopies, legacy owner calls and foreground statistics.
Existing duplicate fixtures now include extracted foreground features instead of
assuming geometry alone is proof.

2026-09-08 Windows/Python 3.13 run: **378 passed** (252 warnings). Related overlap,
grouping and perspective tests: **98 passed**. Six pre-existing Windows temporary
directory failures were fixed in test helpers by restoring cwd before deleting
TemporaryDirectory, including on exceptions. Production DB/workflow behavior is
unchanged. RGB standard deviation now computes the mean once per channel, keeping
the same statistics without quadratic work per foreground crop.

No real validation images or labeled overlap pairs were supplied. Defaults are
conservative starting values, not calibrated accuracy claims. The foreground mask
is a vegetation/background heuristic, not instance segmentation: overlapping crops
can contain the same pixels even for distinct leaves. Histogram bins, illumination,
variegation and similar green plants can confuse color comparisons. Canopy color is
a mixture of its leaves and possible neighboring plants. Ambiguous same-color,
near-identical boxes remain intrinsically difficult. Low-reliability masks retain
potential duplicates. Canopy duplicates may overcount plants, especially across
photos; resolving plant identity requires additional evidence. Existing manual pot
assignment behavior remains unchanged. Pair comparison is quadratic in leaf count.
