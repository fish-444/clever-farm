# CONTRACT — raw_extract v2: single-image plant phenotyping (R0 contract + 3-photo dry run)

Date: 2026-12-06. Status: **R0 contract approved for a dry run ("진행"); extractor written in `model2/raw_extract/` and run on 3 photos (`model2/runs/261206_raw_extract/report.md`). App not modified, nothing installed, nothing trained, `models/registry.json` unchanged.** Sections 1–10 and 12–13 are the R0 text (estimates as written before the run); measured numbers are in section 8 and the run report; owner answers are in section 11.
Source prompts: `CLI_PROMPT_HOMEFARM_C_RAW_EXTRACT_V2_SINGLE_IMAGE_PHENOTYPING_UPGRADE_R0_2026-12-06.md` (this task),
which extends `CLI_PROMPT_HOMEFARM_C_APP_RAW_DATA_EXTRACTOR_SINGLE_PLANT_PHOTO_2026-12-06.md` (schema 0.1).

Files of this R0 (all under `homefarm.C/model2/`, as the owner instructed "start in the model2 folder"; see open choice O0):

| File | What |
|---|---|
| `CONTRACT.md` | this document |
| `raw_extract.schema.json` | proposed schema, `schema_version: "0.2"` (checked with `jsonschema.Draft202012Validator.check_schema` + 4 hand-made records) |
| `validation/ground_truth_availability.csv` | which metric has which labels (32 rows) |
| `raw_extract/` (`extract.py`, `measures.py`, `dryrun.py`) | extractor (`python -I extract.py --photo … --out … [--tier extended]`) and the dry-run / variant-measuring script; added after "진행" |
| `runs/261206_raw_extract/` | dry-run outputs: `photos/<photo_id>/<tier>/…`, `validation/`, `report.md`, `report_tables.md` |

Every number below marked *(recorded)* was read from an existing run folder; every number marked *(estimate)* is a guess to be replaced by the dry run (section 13). No threshold, pass line or default is chosen in this document; choices are in section 11.

---

## 1. Scope and fixed rules

- Output is raw measurement only. No health score, grade, diagnosis, cause, advice, and no pixel class such as yellow / brown / abnormal. `pattern_or_sheen` and `shade_or_dark` appear only as excluded fractions.
- v1 is **Alocasia-only**. A photo judged not Alocasia returns `status: "not_alocasia"` and nothing else (how it is judged: O3).
- Switches: `FARM_RAW_EXTRACT=on|off` (default `off`), `FARM_RAW_EXTRACT_TIER=core|extended` (default `core`). `FARM_ENGINE`, `FARM_LEAF_MASK`, `FARM_ORGAN` keep their meaning. With the new switch off the app behaves exactly as today. `FARM_MASK_REFINE` (owner 2026-12-08): in raw_extract the leaf masks are refined by default **on Kaggle only** for now (owner 2026-12-08; elsewhere unset = `off`; unset on Kaggle = `inbox`: SAM steps 1+2+3, dense CRF P1, hole fill, then the existing score overlap rule; `refine_config.json` `model2_default`; needs SimpleCRF); `=off` gives the old SAM box masks. The app and model1 keep their default `off`.
- Existing files under `data/`, `runs/`, `models/`, `_ref/` are read-only. Existing code is wrapped, not re-implemented.
- All geometry is **projected 2D image geometry**. Physical units appear only with calibration evidence (none exists today → no cm anywhere).
- Depth: Depth Anything V2 **Small** only.

## 2. Pipeline and tiers

```text
photo -> EXIF/size -> existing correction (correct.py) -> canopy v14 + leaf v14 boxes (-> Alocasia gate, O3)
      -> SAM 2.1 masks (one encoder pass per photo) -> per leaf: morphology | contour | keypoints | skeleton | colour | depth stats
      -> K2 petiole points (per canopy crop) -> structural graph -> plant geometry -> provenance -> temporal descriptors -> export
```

| Tier | Contents | Files |
|---|---|---|
| core | morphology, resampled contour, keypoints, plant geometry, colour percentiles (absolute + own-reference), regional colour statistics, per-leaf depth statistics, structural graph, provenance | `raw.json`, `structural_graph.json`, `masks.npz`, `contours.npz` |
| extended | core + dense maps (depth, L*, a*, b*, hue, chroma, dE2000, shading surface, exclusion + validity masks), full contours, skeleton arrays, depth profiles/gradients, texture/spatial descriptors, DINOv2 embedding | + `depth.npz`, `color_maps.npz`, `skeletons.npz`, `petiole_lines.npz` (G4 petiole line probability, owner 2026-12-06: `arrays.petiole_line_prob`, whole photo at long side 1024, no cut-off, no traced lines; weights `C:/homefarm_data/homefarm_c_work/organ_g4r3/output/final.pt`, unregistered) |

Dense arrays core / extended / dropped (correction 12):

| Array | Tier | Note |
|---|---|---|
| leaf masks (bit-packed, per leaf box crop) | core | needed to re-draw and re-measure |
| resampled contour (N points, O2) | core | |
| full contour | extended | |
| relative depth map (model native resolution) + plant-masked validity | extended | photo-resolution copy **dropped** (re-creatable by the recorded bilinear transform) |
| normalised depth map | **dropped** | normalisation parameters are stored instead; map is re-creatable |
| L*, a*, b*, dE2000, shading surface | extended | |
| hue, chroma maps | **dropped (proposal, O8)** | exact functions of a*, b*; storing them adds ~29 % for no information |
| corrected RGB image | **dropped** | re-creatable from photo + recorded gains |
| SAM image embedding, SAM logits | **dropped** | large, not a measurement |
| skeleton pixel coordinates + graph arrays | extended | |
| DINOv2 embedding (per leaf, 384 values) | extended | O7 |

## 3. Existing implementation inventory (read-only; what each produces)

| Path | Produces | Used by raw_extract as |
|---|---|---|
| `phone_analysis/preprocess.py` (`read_rgb`, `to_srgb`, `prepare`) | decoded sRGB array, EXIF orientation applied | input + camera block |
| `phone_analysis/quality.py::measure` | photo-level quality numbers | camera/photo block |
| `phone_analysis/correct.py` (`estimate`, `correct_array`, `apply_gains`, `invert`; `COLOUR_LEVEL="corrected_reference_free_v1"`) | white-balance + exposure gains, corrected pixels | `correction` block |
| `alocasiafarm/alocasia-farm/providers/phone_analysis.py` (`LocalV14Detector`, `StageJoinDetector`) | canopy boxes, leaf boxes, Roboflow stage joined by IoU | `plant.canopy_box`, `leaves[].box`, `stage_proposal` |
| `alocasiafarm/alocasia-farm/providers/leaf_mask.py` (`SamLeafMasker.masks`) | one SAM 2.1 mask per leaf box | `leaves[].mask` |
| `phone_analysis/masks.py` (`clean`, `touches_border`, `shape`, `mask_to_polygons`) | cleaned mask, border flag, basic shape | mask_quality, morphology |
| `phone_analysis/features.py` (`SHAPE_KEYS`, `shape_fields`) | area, length, width, aspect, perimeter, convex area, solidity, eccentricity | morphology (subset) |
| `phone_analysis/leaf_deviation.py` v2.1 (`shading_fit`, `pixel_metrics`, `tip_axis`, `profile`, `resolve_overlaps`, `mask_solidity`, `measure(..., return_maps)`) | shading surface, own-reference Lab median, dE2000, tip axis + tip-to-base profile, edge/centre, exclusion fractions, overlap pixels moved | colour_own_reference, colour_regional (part), tip (derived), colour maps |
| `phone_analysis/colour.py` (`srgb_to_lab`, `chroma_hue`, `_circular`, `stats`, `histograms`, `usable_pixels`, `delta_e2000`, `variegation_split`) | Lab, hue/chroma, circular stats, histograms | colour_absolute |
| `phone_analysis/texture.py::features` | GLCM contrast / energy / homogeneity / correlation (32 levels; 1, 2, 4 px; 4 angles) | texture (extended) |
| `phone_analysis/organ_graph.py` (`skeleton`, `graph`, `prune`, `axial_record`, `blade_candidates`) | Zhang skeleton, skan graph, pruned branches (`geometric_candidate`) | skeleton group |
| `phone_analysis/organ_attach.py` (`lean`, `depth_stats`, `overlaps`, `decide`, `blade_end`, `base_end`, `continuations`) | lean angles of a line, depth along a line, attachment candidates | petiole geometry, graph edges |
| `phone_analysis/organ_depth.py` (`agreement`, `robust`, `line_samples`) + `providers/depth.py` (`DepthAnythingV2HF.infer`, `photo_to_native`, `native_to_photo`, `bilinear`) | relative inverse depth (native float32), flip agreement, transforms | depth group |
| `phone_analysis/organ_pipeline.py` (`analyze`, `front_back`) | owner-line pipeline: lean, front/back by the owner's 20 % rule | `pipeline_lean`, ordering candidates |
| `alocasiafarm/alocasia-farm/providers/organ.py` (`leaf_offset` = `leaf_offset_v1`, `pipeline_lean`) | `leaf_offset_angle_deg`, `leaf_offset_x_over_box_width`, `leaf_offset_dy_over_box_height`; pipeline lean on owner-line photos (sha256 match) | plant_geometry (both, unchanged) |
| `alocasiafarm/alocasia-farm/homefarm_ext.py` (`leaf_deviation_scan`, `_touches_edge`, `organ_offset`, `organ_lean`, `analyze`, `register`) | the app hook; place where `FARM_RAW_EXTRACT` would be read | integration point (later, after approval) |
| `phone_analysis/occlusion.py` | gap prediction on owner lines | not used in v1 (hidden geometry is not exported) |
| K2: `runs/261203_petiole_kp/CONTRACT_K2.md`; weights **outside the repo, unregistered**: `C:/homefarm_data/homefarm_c_work/petiole_kp/output/out/weights/final.pt` (+ `fold1..5.pt`) | 4 petiole points (base, mid, junction, tip) per petiole, on canopy crops scaled to long side 2048, imgsz 1280 | `petioles[].points` (O4) |

Models on disk: `models/registry.json` → `canopy_detector_v14` v1 (imgsz 1024), `leaf_box_detector_v14` v1 (imgsz 1280); `models/sam2.1_hiera_base_plus.pt` (323.6 MB, sha256 in `config/config.json`); HF cache already holds `depth-anything/Depth-Anything-V2-Small-hf` (revision `5426e4f0…`, 99 MB) and `facebook/dinov2-small` (88 MB). **No download is needed for anything in this contract.**

Gaps found by the audit (each has an option in section 11):

1. **No pot detector and one human pot box in all labels** → `pot_box`, every pot-relative value and `canopy_pot_association` would be `unresolved: no_pot_box` on practically every photo.
2. **`leaf_offset` today is normalised by the canopy box** (`x_over_box_width`, `dy_over_box_height`), not by pot width as schema 0.1 wrote. The existing function is exported unchanged; a pot-normalised copy is a new quantity (O5).
3. **The "convexity 0.43" rule is a solidity rule** (`mask_min_solidity`, area / convex-hull area, `config/plant_state.json`). The label requested by the prompt is kept; both solidity and convexity (hull perimeter / perimeter) are exported as continuous values and the label's meaning is documented in `existing_rules_in_effect`.
4. **K2 is not connected to the app and is unregistered**; it predicts petiole points only (no plant base, stem junction, lobe points). Its `mid` is a model output; the contract's `mid_derived` is the fixed half-line rule; both are kept under different names.
5. **`pipeline_lean` runs only on photos with owner petiole lines.** A lean from K2 points would be a third, new quantity (`petiole_points_lean`), never written into `pipeline_lean`.
6. **No Alocasia / not-Alocasia classifier exists** (O3).
7. **The canopy detector misses oblique and close-up photos** (`runs/261203_canopy_check/`): `no_canopy_box` will be frequent there, and with it K2 (needs a canopy crop), `leaf_offset` and canopy-cropped arrays (crop fallback: O9).
8. **603 human leaf masks exist** (RLE, classes `leaf` 574 + `old` 29, on 35 of the 175 photos) — the prompt's starting point "no human leaf masks" is not right. How they were drawn is unknown (O10).

## 4. Field-to-algorithm mapping by feature group

Licences in this section were verified on 2026-12-06 from installed package metadata and the upstream pages listed in section 5.

### 4.1 Leaf morphology
- **Fields:** `area_px`, `perimeter_px`, `centroid_xy`, `equiv_radius_px`, `major_axis_px`, `minor_axis_px`, `principal_axis_axial_deg` (0–180), `feret_max_px`, `feret_min_px`, `max_projected_width_px`, `aspect_ratio`, `convex_area_px`, `convexity`, `solidity`, `circularity`, `eccentricity`, `bbox_occupancy`; each area also `/ pot_width_px²`, each length `/ pot_width_px` (unresolved without a pot box). `mask_quality`: `sam_score`, `solidity`, `convexity`, `border_contact_frac`, `n_fragments`, `largest_part_share`, `cleanup_change_share`, `overlap_px_moved`, `visible_mask_area_px`, plus `existing_rule` entries.
- **Existing implementation:** `masks.shape`, `features.shape_fields`, `leaf_deviation.mask_solidity`, `masks.touches_border`, `homefarm_ext._touches_edge`.
- **Candidate algorithm:** `skimage.measure.regionprops` (area, axes, orientation, eccentricity, `feret_diameter_max`, solidity, extent) + `cv2.minAreaRect` (min Feret, rotating calipers) + `cv2.arcLength` / `cv2.convexHull`.
- **Source + licence:** scikit-image 0.26.0 BSD-3; opencv-python 5.1.0.95 Apache-2.0. Installed.
- **Required input:** cleaned SAM mask, leaf box, photo size, pot width (optional).
- **Expected output:** scalars per leaf.
- **Units / coordinates:** px, px², degrees (axial 0–180, image frame, 0 = +x, y down — to be fixed in code and written in `_meta`), photo pixels + normalised copies.
- **Measurement type:** `derived`, `source: ["leaf_box_v14", "sam2.1", ...]`, `is_proposal: true`.
- **Model dependency:** leaf detector v14, SAM 2.1.
- **Tier:** core.
- **Known limitations:** projected shape of a tilted / folded / occluded leaf, not leaf size; mask is a proposal; values change with camera angle; perimeter depends on mask resolution.
- **New code required:** Feret min/max, circularity, convexity, bbox occupancy, continuous mask-quality values, pot normalisation (small wrappers).
- **Validation + ground truth:** compare with the same values from the 603 human masks (partial, O10); no physical ground truth.

### 4.2 Contour
- **Fields:** `contour_resampled_xy[N]` (arc-length uniform, start at the derived tip, clockwise), `contour_normalised[N]` (translation to centroid, rotation to tip axis, scale by sqrt(area); normalisation written in `_meta`), `curvature_signed_percentiles`, `curvature_histogram`, `symmetry_about_tip_axis` (IoU of mask and its mirror about the tip axis; also left/right area ratio), `width_profile[n_bins]` along the tip axis, `boundary_irregularity` (perimeter / hull perimeter; std of radial distance), full contour (extended).
- **Existing implementation:** `masks.mask_to_polygons`, `leaf_deviation.tip_axis`, `leaf_deviation.profile` (binning along the axis).
- **Candidate algorithm:** `cv2.findContours(CHAIN_APPROX_NONE)` → arc-length resampling (numpy) → discrete curvature on the smoothed resampled contour; width profile by projecting mask pixels on the tip axis.
- **Source + licence:** OpenCV Apache-2.0, numpy BSD-3. PlantCV (MPL-2.0, **not installed**) offers similar functions; not needed (O6).
- **Required input:** cleaned mask, tip axis. **Expected output:** arrays in `contours.npz`, scalars in `raw.json`.
- **Units / coordinates:** px (photo) and unitless normalised; curvature in 1/px and in 1/sqrt(area).
- **Measurement type:** `derived`, proposal (SAM).
- **Model dependency:** SAM 2.1. **Tier:** core (resampled, statistics), extended (full contour).
- **Known limitations:** curvature depends on N and smoothing (O2); symmetry is about a geometric axis, not the midrib; an occluded leaf gives the contour of its visible part.
- **New code required:** yes (resampling, curvature, symmetry, width profile).
- **Validation + ground truth:** partial (human masks, O10); repeatability under resize / JPEG.

### 4.3 Keypoints
- **Fields:** per leaf `tip`, `base`, `petiole_attachment`, `max_width_a`, `max_width_b`, `central_axis` (two end points), `midrib_candidate` (always `visibility: 0`, `unresolved` in v1 unless O4c), `lobe_endpoints[]`; per petiole `base`, `junction`, `tip`, `mid_model`, `mid_derived`. Each point: `x, y, x_norm, y_norm, visibility, source, measurement_type, origin (detected|derived), is_proposal, model_score`.
- **Existing implementation:** `leaf_deviation.tip_axis` (derived tip; owner confirmed it on leaves A/B only, and it can land on a basal lobe of an arrowhead leaf — C40 ③); K2 weights + `CONTRACT_K2.md`.
- **Candidate algorithm:** K2 (YOLO11s-pose) for petiole points; geometry for leaf points (extreme points along / across the tip axis; lobe endpoints as convexity-defect neighbours opposite the tip).
- **Source + licence:** K2 = our weights trained with Ultralytics 8.4.216 (**AGPL-3.0**, same as the v14 detectors already used). 
- **Required input:** canopy crop scaled to long side 2048 (K2 training recipe), leaf masks.
- **Expected output:** points with visibility 0/1/2; visibility-0 points carry no coordinates (enforced by the schema).
- **Units / coordinates:** photo px + normalised.
- **Measurement type:** `proposal` (K2, `origin: detected`), `derived` (geometry).
- **Model dependency:** canopy detector (crop), K2, SAM.
- **Tier:** core.
- **Known limitations:** K2 point mAP50 0.36 (folds 0.13–0.56), K3 scoring pending, no top views in training, needs a canopy box; K2 visibility output vs. the 0/1/2 scale needs a stated mapping (model keypoint confidence is exported as `model_score`; the cut that maps it to 1 vs 2 is an existing-or-owner choice, O4); PCA / tip axis is not the midrib.
- **New code required:** K2 inference wrapper + crop recipe, leaf-level derived points, lobe endpoints.
- **Validation + ground truth:** yes for petiole points (K1/K2 labels, 53 items / 36 photos / 257 objects; out-of-fold only); partial for leaf tip; none for leaf base, max-width, lobes, midrib.

### 4.4 Skeleton
- **Fields:** per leaf mask: `n_endpoints`, `n_branch_points`, `n_branches`, `total_length_px`, `longest_path_length_px`, `fragmentation` (number of skeleton components), `branch_length_percentiles`, `local_orientation_axial_hist`, `path_curvature_percentiles`; arrays (extended): skeleton pixel coordinates, distance-transform width at each pixel, skan branch table. Petiole centrelines: owner lines where they exist; K2 polyline base–mid–junction as `proposal`.
- **Existing implementation:** `organ_graph.skeleton` (skimage Zhang), `organ_graph.graph` / `prune` (skan 0.13.1), `axial_record`.
- **Candidate algorithm:** existing Zhang thinning + skan; `skimage.morphology.medial_axis` for width-at-skeleton; longest geodesic path through the skan graph (NetworkX).
- **Source + licence:** scikit-image BSD-3, skan 0.13.1 BSD-3, networkx 3.7 BSD-3. Installed.
- **Required input:** cleaned mask. **Expected output:** scalars + `skeletons.npz`.
- **Units / coordinates:** px, axial degrees.
- **Measurement type:** `geometric_skeleton` (always), proposal.
- **Model dependency:** SAM 2.1. **Tier:** scalars core (cheap) or extended (O11); arrays extended.
- **Known limitations:** a mask skeleton is geometry, not a vein or a midrib; branch count is very sensitive to mask boundary noise and to the existing prune parameters (`spur_ratio 1.0`, `support_min_px 6`, unchanged).
- **New code required:** small (per-leaf wrapper, longest path, statistics).
- **Validation + ground truth:** none for leaf skeleton; partial for petiole centrelines (owner lines); repeatability only.

### 4.5 Structural graph
- **Fields:** `structural_graph.json`: nodes `{id, type: plant_base|stem_junction|petiole_base|leaf_petiole_attachment|leaf_tip|leaf_instance, xy, visibility, source}`; edges `{id, a, b, organ_type: stem|petiole|leaf_petiole_association|parent_child, length_px, orientation_deg, path_xy, association_score, visibility, source, candidates[]}`.
- **Existing implementation:** `organ_attach.decide` / `blade_end` / `base_end` / `continuations` (owner-line pipeline), thresholds in `config/organs.json`.
- **Candidate algorithm:** nodes from K2 points and leaf masks; leaf–petiole candidates from continuous components (distance from K2 junction to leaf mask in petiole widths or px, whether the junction lies inside the leaf box / mask, direction agreement between petiole and tip axis). **All candidates are stored with their components; a single `chosen` link is written only by an existing rule or an owner-approved rule (O12), otherwise `status: unresolved`.**
- **Source + licence:** networkx BSD-3 (serialisation only; plain JSON is enough).
- **Required input:** K2 points, leaf masks/boxes, canopy box. **Expected output:** JSON graph.
- **Units / coordinates:** px, degrees (directional 0–360 for edges with a base→tip direction).
- **Measurement type:** `inferred_relation` (associations), `proposal` (nodes), `unresolved`.
- **Model dependency:** canopy detector, K2, SAM.
- **Tier:** core.
- **Known limitations:** `plant_base` and `stem_junction` nodes have no source today (K2 gives a base per petiole, not a plant base) → `unresolved` unless owner labels exist for the photo; Alocasia petioles are often hidden by leaves → many `occluded` / `no_petiole_found`; nothing behind a leaf is drawn.
- **New code required:** yes (graph assembly, candidate listing).
- **Validation + ground truth:** no explicit association or graph labels → accuracy **not measurable**; coverage only.

### 4.6 Depth
- **Fields:** leaf (core): `rel_depth_{mean, median, std, min, max}`, `percentiles {p5..p95}`, `histogram`, `depth_at_{tip, base, centroid}`, `tip_minus_base`; (extended) longitudinal / transverse profiles, gradient-magnitude distribution. Organ level (proposals): pairwise `median_diff` between overlapping leaves and between leaf and petiole, `ordering_candidate`, `occlusion_candidate`, depth along K2 petiole path. Image (extended): native map, validity mask, `normalisation` parameters (photo min / max / median / IQR), output resolution, direction (`nearer = larger`), resize transform, `flip_agreement`.
- **Existing implementation:** `providers/depth.py::DepthAnythingV2HF`, `organ_depth.agreement / robust / line_samples`, `organ_attach.depth_stats`, `organ_pipeline.front_back`, `leaf_deviation.resolve_overlaps_by_depth` (code only, not wired).
- **Candidate algorithm:** existing integration; statistics with numpy on mask pixels sampled through `photo_to_native`.
- **Source + licence:** Depth Anything V2 **Small**, Apache-2.0 (verified: model card tag and upstream README; Base / Large / Giant are CC-BY-NC-4.0 and are not used). transformers 5.24.1 Apache-2.0.
- **Required input:** uncorrected or corrected RGB (the existing integration's choice is kept and recorded), masks.
- **Expected output:** scalars; `depth.npz` in extended.
- **Units / coordinates:** unitless relative inverse depth, model-native grid + transform.
- **Measurement type:** `proposal`; orderings `inferred_relation`.
- **Model dependency:** Depth Anything V2 Small (pinned revision). **Tier:** as listed.
- **Known limitations (written into `_meta.limits` of every depth group):** relative, not metric; not comparable across photos; depth variation is not physical curvature; gradients are not calibrated surface normals; hidden surfaces are not measured; the existing 20 % front/back rule (`front_back_rule.min_depth_diff_share 0.2`) is reported as `existing_rule`, the raw difference is always exported.
- **New code required:** per-leaf statistics, profiles, pair table (small).
- **Validation + ground truth:** repeatability (flip, crop, resize, JPEG) measurable; ordering accuracy **not measurable** on unbiased data (owner check answers were used to choose the rule); metric accuracy none.

### 4.7 Colour statistics
- **Fields:** `colour_absolute`: percentiles (p1, p5, p10, p25, p50, p75, p90, p95, p99) of original R/G/B, corrected R/G/B, corrected L*/a*/b*, chroma; hue circular mean / resultant length / circular std + percentiles on the unwrapped arc; `n_pixels_used`. `colour_own_reference`: `own_ref_lab_median`, `de2000_percentiles`, `shading_surface {order, fit_rmse_L, applied}`. `colour_regional` (continuous only): tip-to-base profile (existing 10 bins), centre-to-margin and distance-from-boundary profile, left/right halves, normalised grid (O13), each as mean L*, a*, b*, dE2000 and n pixels. `excluded_pixel_frac {pattern_or_sheen, shade_or_dark, clipped, edge_band}`. `values_withheld_reason`.
- **Existing implementation:** `correct.py`, `colour.py` (`stats`, `_circular`, `usable_pixels`, `delta_e2000`), `leaf_deviation.measure` / `pixel_metrics` / `profile`.
- **Candidate algorithm:** existing code; regional masks from the distance transform and the tip axis.
- **Source + licence:** own code; numpy / OpenCV / scikit-image.
- **Required input:** photo, correction gains, cleaned masks. **Expected output:** scalars and short arrays.
- **Units / coordinates:** sRGB 0–255, CIELAB (D65), degrees, dE2000.
- **Measurement type:** `derived`, proposal (mask from SAM); correction is reference-free (`corrected_reference_free_v1`), so "absolute" means corrected-without-a-chart.
- **Model dependency:** leaf detector, SAM. **Tier:** core.
- **Known limitations:** no colour chart → absolute values depend on light and phone processing; own-reference deviation is ~0 for a uniformly discoloured leaf, so both blocks are always exported and neither replaces the other; existing withholding rules stay (border 2 px, solidity < 0.43, `leaf_min_measured_px 200`) — **whether raw_extract also withholds or exports with a flag is O14**.
- **New code required:** absolute percentile block, left/right, centre-to-margin, grid (small); the v2.1 class thresholds (T_L, T_a, …) are **not** applied to produce any class in raw_extract.
- **Validation + ground truth:** repeatability and sensitivity (brightness, JPEG) measurable; absolute accuracy none.

### 4.8 Colour maps
- **Fields:** `color_maps.npz`: `L`, `a`, `b`, `de2000`, `shading_surface`, masks `pattern_or_sheen`, `shade_or_dark`, `valid` (bit-packed); hue / chroma per O8.
- **Existing implementation:** `leaf_deviation.measure(..., return_maps=True)`.
- **Candidate algorithm:** existing maps, cropped to the canopy box + margin, float16, `np.savez_compressed`.
- **Source + licence:** own code. **Required input:** as 4.7. **Expected output:** arrays with `array_ref` metadata (shape, dtype, coordinate system, crop offset, units, normalisation, validity mask, source, sha256).
- **Units:** CIELAB, dE2000. **Measurement type:** `derived`, proposal. **Model dependency:** SAM. **Tier:** extended.
- **Known limitations:** float16 keeps ~3 significant decimals for L* (step ≈ 0.06 near 100) — precision loss to be measured in the dry run before it is accepted; exclusion masks come from v2.1 `proposed` thresholds and are exported as excluded regions only.
- **New code required:** cropping + metadata + writer.
- **Validation:** round trip (maps re-read give the same statistics as `raw.json` within the measured float16 error); visual overlays.

### 4.9 Spatial texture
- **Fields (candidates, investigate runtime first):** GLCM (existing 4 properties × 3 distances), LBP histogram, Moran's I of L* and dE2000 (global, at fixed lags), variogram at fixed lags, gradient-magnitude distribution of L*/a*/b*.
- **Existing implementation:** `texture.features` (GLCM).
- **Candidate algorithm:** `skimage.feature.graycomatrix` (existing), `skimage.feature.local_binary_pattern`; Moran's I and variogram in numpy on a subsampled lattice (no new dependency; `libpysal` / `esda` are **not** installed and not needed for the global statistic).
- **Source + licence:** scikit-image BSD-3.
- **Required input:** L* map, valid mask. **Expected output:** scalars / short vectors.
- **Units:** unitless; lags in px and in sqrt(area) fractions. **Measurement type:** `derived`, proposal. **Model dependency:** SAM. **Tier:** extended.
- **Known limitations:** all are resolution- and focus-dependent; Alocasia veins and sheen dominate texture; no recommendation is made before per-leaf runtime is measured in the dry run (O15).
- **New code required:** LBP wrapper, Moran's I, variogram, gradients.
- **Validation:** repeatability only; no ground truth.

### 4.10 Plant geometry
- **Fields:** `canopy {area_px (mask union), width_px, height_px, hull_area_px, centroid_xy, orientation_axial_deg, occupancy}`, `radial_leaf_distribution` (leaf centroid angle/distance from the reference point), `leaf_orientation {axial circular stats}`, `leaf_direction {directional circular stats, base→tip}`, `leaf_spacing` (nearest-neighbour centroid distances), `overlap_candidates` (pairwise box IoU and mask overlap px before resolution), `leaf_area_distribution`, `petiole_length_distribution`, `petiole_orientation_distribution`, `leaf_to_reference_displacement`, `plant_to_pot_displacement`, `vertical_distribution`, `leaf_count_detected`, `leaf_count_border_touching`, **`leaf_offset`** (existing, unchanged) and **`pipeline_lean`** (existing, unchanged).
- **Existing implementation:** `providers/organ.py::leaf_offset`, `::pipeline_lean`, `colour._circular`, `leaf_deviation.resolve_overlaps`.
- **Candidate algorithm:** numpy / OpenCV on boxes, masks and K2 points; axial statistics on doubled angles, directional on plain angles, kept as separate groups.
- **Source + licence:** own code + OpenCV.
- **Required input:** canopy box, leaf masks, K2 points, pot box (optional).
- **Units / coordinates:** px, plant-relative (origin = canopy box bottom centre, the same point `leaf_offset_v1` uses), pot-relative when a pot box exists.
- **Measurement type:** `derived`, proposal.
- **Model dependency:** canopy + leaf detectors, SAM, K2. **Tier:** core.
- **Known limitations:** `leaf_offset` is not a lean and depends on the camera angle; no canopy box → `leaf_offset` `unresolved: no_canopy_box` (C40 "다", unchanged); `pipeline_lean` exists only for owner-line photos; the two are computed by separate code paths and a unit check asserts neither is populated from the other; "plant base" is the canopy-box bottom centre, a proxy; pot displacement unresolved without pot boxes.
- **New code required:** distributions and canopy shape (small); no change to the two existing quantities.
- **Validation:** canopy polygon comparison is descriptive only (different definition); no ground truth for the distributions.

### 4.11 Camera metadata
- **Fields:** `original_size`, `exif_orientation`, `make`, `model`, `focal_length_mm`, `focal_length_35mm`, `exposure_time`, `iso`, `f_number`, `capture_time`, `intrinsics`, `rotation`, `crop_resize_transforms`, `lens_correction`, `camera_pose`, `reference_object_size`, photometric correction parameters.
- **Existing implementation:** `preprocess.read_rgb` (orientation), `correct.estimate` (gains).
- **Candidate algorithm:** Pillow `Image.getexif()` (+ pillow-heif for HEIC). 
- **Source + licence:** Pillow 13.0.0 (MIT-CMU), pillow-heif 1.8.1 (BSD-3). Installed.
- **Units:** as in EXIF. **Measurement type:** `direct`. **Model dependency:** none. **Tier:** core.
- **Known limitations:** intrinsics, pose, lens correction and reference object size are never available today → `null` with a reason; photos passed through messengers lose EXIF; no pixel-to-cm conversion.
- **New code required:** EXIF reader (small).
- **Validation:** direct read; coverage count per field.

### 4.12 Provenance
- **Fields:** `code_version`, `params_sha256`, `model_files[{role, name, path, sha256, licence, revision, reproducibility}]`, `remote_calls[{service, model_version, response_sha256, called_at}]`, `switches`, `runtime_s` per stage, `timestamp`; per value `source[]` and `is_proposal` (wrapper or group `_meta`, O1); `existing_rules_in_effect[]`.
- **Existing implementation:** `homefarm_ext.engine_info` / `settings_info`, `models/registry.json` sha256, `config/config.json` SAM sha256, `phone_analysis.provenance`.
- **Rule:** provenance propagates — every value computed from a model output lists that model and is `is_proposal: true`. The repository is not a git repository (`code_version` = sha256 over the package source files instead of `git describe`).
- **Tier:** core. **New code required:** small. **Validation:** schema check; reproducibility test (section 7.3).

### 4.13 Temporal descriptors
- **Fields:** `external_plant_id` (caller-given or null), `photo_id`, `capture_time`, `leaf_local_id`, normalised contour, shape descriptor vector (the scale-free morphology values), colour descriptor (Lab medians + hue stats), position relative to the reference point (plant-relative, canopy-normalised), orientation, camera metadata, optional DINOv2 CLS embedding of the masked leaf crop (384 values, float16).
- **Existing implementation:** none for matching (`runs/261203_bottleneck_plans/PLAN_same_leaf_over_time.md` is a plan); DINOv2 was used once in `runs/261203_leaf_stage_v1/p2_bprobe.py`.
- **Source + licence:** DINOv2 code and weights Apache-2.0 (verified: upstream README "DINOv2 code and model weights are released under the Apache License 2.0"; HF tag `apache-2.0`; the Cell-DINO / XRay-DINO non-commercial variants in the same repository are **not** used). `facebook/dinov2-small` is already cached.
- **Measurement type:** `derived` / `proposal`. **Tier:** descriptors core, embedding extended (O7).
- **Known limitations:** `persistent_leaf_id` is always `null`; photo-local ids are a sort order (left-to-right, then top-to-bottom) and change when a leaf is added or the camera moves; no matching is done; no plant ids across dates exist in the data today.
- **New code required:** descriptor assembly; embedding wrapper.
- **Validation:** none possible (no cross-date labels); embedding repeatability only.

### 4.14 Species-independence (note only, nothing is designed for it)

| Component | Later species-independent? |
|---|---|
| camera metadata, correction, colour statistics and maps, texture, depth, morphology, contour, skeleton geometry, provenance, storage | yes (need only a mask) |
| SAM box-prompt masks | yes, given boxes |
| canopy / leaf detectors v14, leaf stage, K2 petiole points, tip rule, lobe points, leaf–petiole association, structural graph node types, `leaf_offset`, `pipeline_lean` | no (trained or defined on Alocasia) |

## 5. Candidate repositories (licence, API, local compatibility; nothing installed)

| Library | Version here | Licence (verified) | Use | Compatibility |
|---|---|---|---|---|
| OpenCV (`opencv-python`) | 5.1.0.95 | Apache-2.0 (package metadata) | contours, hull, min-area rect, distance transform | installed, already used |
| scikit-image | 0.26.0 | BSD-3 (metadata) | regionprops, skeletonize, medial axis, GLCM, LBP | installed, already used |
| skan | 0.13.1 | BSD-3 (metadata + upstream) | skeleton graph | installed, already used (`organ_graph.py`) |
| NetworkX | 3.7 | BSD-3 (metadata) | longest path, graph JSON | installed |
| SciPy / NumPy | 1.18.1 / 2.5.4 | BSD-3 | statistics | installed |
| PyTorch / torchvision | 2.15.0+cpu / 0.29.2+cpu | BSD-style (see metadata) | model runtime | installed, CPU only |
| transformers | 5.24.1 | Apache-2.0 | Depth Anything V2 Small, DINOv2 loaders | installed |
| Depth Anything V2 **Small** (`…-Small-hf`, rev `5426e4f0…`) | cached | Apache-2.0 (HF tag + upstream README; Base/Large/Giant CC-BY-NC-4.0, **excluded**) | relative depth | cached, existing integration |
| DINOv2 small (`facebook/dinov2-small`) | cached | Apache-2.0 (HF tag + upstream README) | optional embedding | cached |
| SAM 2.1 hiera base+ | vendored repo + `models/sam2.1_hiera_base_plus.pt` | Apache-2.0 code and checkpoints (upstream README) | leaf masks | existing integration (vendored path in `config/config.json`; not a pip package) |
| Ultralytics | 8.4.216 | **AGPL-3.0** | v14 detectors, K2 | installed; licence already applies to the app's current detectors — a deployment question for the owner, unchanged by this task |
| PlantCV | not installed | MPL-2.0 (upstream) | morphology / skeleton helpers | **not needed**: every function wanted is covered by OpenCV + scikit-image + skan; its pinned dependencies against numpy 2.5 / opencv 5.1 were not tested (no install allowed). Option in O6 |
| pycocotools | not installed | BSD | RLE decode of the human masks | not needed (`mask_shape_survey.py` already decodes them without it) |

## 6. Dependency and runtime plan (estimates only)

New dependencies: **none**. New downloads: **none**. Machine: CPU only, 12 physical cores; app env `C:\Users\sho36\.venvs\homefarm_c` (Python 3.13.3).

| Stage | Loads once per process | Per photo | Basis |
|---|---|---|---|
| read + EXIF + correction | — | < 0.3 s | estimate |
| canopy + leaf detection | 2 YOLO11s | 1.9–2.6 s warm | recorded, `runs/261203_app_leaf_mask/` |
| Roboflow stage (if key + network) | — | network dependent | not measured |
| SAM 2.1 | 6.9 s load | 3.7–4.0 s encoder + ≈ 0.08 s / leaf box | recorded, `runs/261203_bottleneck_t1/` |
| deviation v2.1 (colour own-reference) | — | 1–2 s for 2–3 leaves; 8.5 s for 38–39 leaves | recorded |
| morphology + contour + absolute colour + regional | — | ≈ 0.05–0.2 s / leaf | estimate |
| K2 petiole points | 1 YOLO11s-pose | ≈ 0.5–1.5 s / canopy crop | estimate (never timed) |
| depth (Small) | 2.8 s warm load (55 s cold) | ≈ 2.5 s | recorded, `runs/261203_app_organ/`, C40 |
| graph + plant geometry + export | — | < 0.5 s | estimate |
| **core total, single-plant photo (2–3 leaves)** | | **≈ 11–15 s** | sum |
| **core total, shelf photo (≈ 40 leaves)** | | **≈ 25–40 s** | sum |
| extended: maps + skeleton arrays + writing | — | + 1–4 s | estimate |
| extended: texture / spatial descriptors | — | + unknown per leaf (to be measured first, O15) | — |
| extended: DINOv2 small | ≈ 1–3 s load | ≈ 0.05–0.15 s / leaf | estimate |

Peak RAM *(recorded)*: 1.47 GB (detectors + SAM, single plant), 1.72 GB with depth, 2.73 GB on shelf photos. With K2 and DINOv2 added: ≈ 2–3.5 GB *(estimate)*. Known issue kept: load order of SAM and transformers (`providers/organ.py` workaround).

Batch note: the 175-photo coverage run would take ≈ 45–90 min on this PC *(estimate)* — above the house limit (10 min / 4 GB → Kaggle, private dataset, upload approval). Where it runs is O16.

## 7. Validation plan (no acceptance thresholds anywhere)

Ground truth first: `validation/ground_truth_availability.csv`. Summary: measurable against human labels = leaf count, leaf / canopy boxes, leaf stage, petiole keypoints (out-of-fold); partial = leaf masks and mask-derived shape (603 masks, provenance unknown, O10), leaf tip, petiole centrelines; **not measurable** = pot boxes and anything pot-relative, leaf–petiole association, graph, depth ordering, metric depth, occlusion, absolute colour, leaf base / midrib / lobes, temporal matching. For each "no", the CSV names the labelling that would be needed. No proxy ground truth is invented.

### 7.1 Accuracy (only where ground truth exists) → `validation/accuracy.csv`
- Leaf count error and box agreement on the 175 photos using the existing out-of-fold predictions (the final weights saw every photo).
- Petiole keypoints: px and normalised distance per point type, missing-point rate, visibility agreement, image-plane angle error — K2 fold models on their held-out items only.
- Mask IoU / Dice / boundary F and shape-value differences on the 603 human masks — only if the owner confirms they are hand-drawn (O10).

### 7.2 Coverage → `validation/coverage.csv`
Per failure code and per field group: on how many photos / leaves / petioles a value is produced vs. unresolved. Counts only.

### 7.3 Repeatability and reproducibility → `validation/reproducibility.json`
- Local deterministic code (geometry, colour, export): same photo twice → byte-identical `raw.json` except `provenance.timestamp` and `runtime_s`.
- Local model inference on CPU (YOLO, SAM, depth, K2, DINOv2): tested the same way; if not byte-identical, the measured maximum difference is reported as the tolerance (measured, not chosen). No GPU is used here; on a GPU the tolerance must be re-measured.
- Roboflow stage: response sha256 and model version recorded; marked `remote_not_reproducible_over_time`.
- Depth: spread under horizontal flip, small crops, resize, JPEG quality. Colour: spread under brightness change and JPEG quality; absolute vs own-reference behaviour side by side.

### 7.4 Visual inspection → `validation/overlays/`
Re-drawn boxes, masks, contours, keypoints, skeletons and graph edges from the saved files on the photo. For the owner's eye; no automatic pass line.

### 7.5 Operational → `validation/runtime.csv`
Per stage and per tier: seconds (median, worst), peak RAM, model load time, bytes written, failure-code frequency.

### 7.6 Unit checks
Schema validation of every output; visibility-0 points carry no coordinates; `pipeline_lean` and `leaf_offset` never populated from each other; no forbidden word (verdict / class names) in any key or value.

## 8. Storage architecture and size estimates

```text
<run root>/                      # location: O0
├── CONTRACT.md, raw_extract.schema.json, index.csv, report.md
├── photos/<photo_id>/
│   ├── raw.json                 # core
│   ├── structural_graph.json    # core
│   ├── masks.npz                # core: per-leaf bit-packed mask in its box crop + offsets
│   ├── contours.npz             # core: resampled; extended adds full contours
│   ├── depth.npz                # extended: native-resolution map + validity + transform
│   ├── color_maps.npz           # extended: canopy-box crop + margin, float16
│   └── skeletons.npz            # extended
└── validation/{overlays/, ground_truth_availability.csv, coverage.csv, accuracy.csv, runtime.csv, reproducibility.json}
```

Array rules: crop to canopy box + margin (margin value: O9), float16 unless the dry run shows precision loss that matters, `np.savez_compressed` (lossless), every array described by an `array_ref` (shape, dtype, coordinate system, crop offset, scale, units, normalisation, validity mask key, source, sha256, tier). Quantitative maps are never stored only as images.

Size per photo *(estimates; formula first so the dry run can replace them)*:

| Item | Formula | Single plant (3 leaves, canopy crop ≈ 1500 × 1500 px) | Shelf photo (≈ 40 leaves, crop ≈ full 2576 × 2576) |
|---|---|---|---|
| `raw.json`, compact form | ≈ 5–8 KB / leaf + ≈ 5 KB | ≈ 25 KB | ≈ 0.3 MB |
| `raw.json`, full wrapper on every value | ≈ 8–10 × compact | ≈ 0.2 MB | ≈ 2.5–3 MB |
| `structural_graph.json` | ≈ 1–2 KB / leaf | ≈ 5 KB | ≈ 60 KB |
| `masks.npz` | box area / 8 before deflate | ≈ 20–60 KB | ≈ 0.2–0.5 MB |
| `contours.npz` core | N × 2 × 4 bytes / leaf (N = 128 → 1 KB) | ≈ 3 KB | ≈ 40 KB |
| **core total** | | **≈ 0.1–0.3 MB** | **≈ 0.6–4 MB** |
| `depth.npz` (native ≈ 518 × 518, float16) | H × W × 2 | ≈ 0.4–0.5 MB | same |
| `color_maps.npz` (5 float16 maps + 3 bit masks) | 5 × Hc × Wc × 2 | 22.5 MB raw → ≈ 10–20 MB | 66 MB raw → ≈ 30–60 MB |
| `skeletons.npz`, full contours | small | ≈ 0.1 MB | ≈ 1 MB |
| DINOv2 embedding | 768 bytes / leaf | 2 KB | 31 KB |
| **extended total** | | **≈ 10–20 MB** | **≈ 30–60 MB** |

**Measured in the dry run (2026-12-06, 3 single-plant photos with 2–3 leaves, 2576 × 2576; no shelf photo measured):** as written the layout is `photos/<photo_id>/<tier>/…`, extended also writes `embeddings.npz`, and the run folder has `report_tables.md`. Core total 72–111 KB (`raw.json` 56–75 KB with group `_meta`; 146–204 KB with the full wrapper; `masks.npz` 4–9 KB; `contours.npz` 12–25 KB; graph 1.0–1.3 KB). Extended total 1.4–8.8 MB (`color_maps.npz` 1.06–8.3 MB, `depth.npz` 0.26–0.28 MB, `skeletons.npz` 7–21 KB, `embeddings.npz` 2–3 KB). The estimates above were too low for `raw.json` and too high for the colour maps and depth.

Flags for app deployment: (1) extended colour maps are 100–200 × the core size — unsuitable for every app call or for a database row; extended should stay request-only and off-database; (2) the full wrapper on every value makes shelf-photo JSON megabytes; (3) dense arrays inside OneDrive would sync tens of MB per photo — earlier runs kept such arrays under `C:/homefarm_data/homefarm_c_work/` (O0); (4) size-reduction options for the maps are in O8.

## 9. Existing thresholds in effect (listed, unchanged, none added)

| Rule | Value | Where | Effect on raw_extract |
|---|---|---|---|
| detector confidence | 0.25 | `providers/phone_analysis.py` (`CONFIDENCE`) | which boxes exist |
| detector image sizes | canopy 1024, leaf 1280 | `models/registry.json` | detection input |
| stage join IoU | 0.3 (`FARM_STAGE_JOIN_IOU`) | same | Roboflow stage attached to a local leaf box |
| duplicate-box rule | off by default (`FARM_LEAF_DUP_RULE`; IoU 0.5–0.7, weaker < 0.4) | same | none unless switched on |
| plant match IoU | 0.3 (`PLANT_MATCH_IOU`) | `providers/organ.py` | owner-line plant ↔ canopy box |
| SAM max side | 1536 px, threads 4 | `config/config.json` | mask resolution |
| mask cleanup | open 0.02, close 0.04, min area 400 px / 0.0002, cleanup_change_share 0.1 | `config/config.json` `leaf_colour.mask` | cleaned mask |
| pixel usability | edge band 3 px, clip high 250 / low 5, dark V ≤ 0.08, glare V ≥ 0.95 & S ≤ 0.15 | `leaf_colour.pixels` | which pixels enter colour statistics |
| border rule | mask within 2 px of the photo edge (`EDGE_TOUCH_PX`) | `homefarm_ext.py` | leaf counted, deviation withheld (`border_mask`) |
| `existing_rule: convexity_lt_0.43_withhold_colour` | `mask_min_solidity` 0.43 (solidity = area / hull area; owner-chosen 2026-12-04, C45) | `config/plant_state.json` | leaf counted, colour deviation withheld (`mask_low_convexity`) |
| minimum measured pixels | 200 (`leaf_min_measured_px`) | same | deviation withheld below it |
| overlap rule | `higher_detector_confidence_keeps` | same | overlapping pixels go to the higher-score leaf; pixels moved are exported |
| shading surface | degree 2, 10 iterations, Huber k 1.345, ≤ 200 000 sample px, seed 0 | same | own-reference colour |
| v2.1 class thresholds | T_L 10, T_a 8, T_b 8, T_h_yellow 3°, T_c 8, T_h_red 15° (`proposed`) | same | used **only** to delimit the two exclusion masks; no class is exported |
| profile / regions | 10 bins, edge range [0, 0.2], centre range [0.5, 1.0], tip end share 0.15, blob min 100 px | same | regional statistics |
| variegation | single-tone max dE 10 | `config/config.json` | not exported as a class; raw split values only if requested |
| histograms / GLCM | hue 36 bins, ab 32 bins; GLCM 32 levels, 1/2/4 px, 4 angles | `config/config.json` | histogram shapes |
| correction | `background_shades_of_grey` p 6, gains 0.5–2.0, background min share 0.05; exposure target 0.18, gains 0.5–2.0, max new clipped share 0.01 | `config/config.json` | corrected pixels |
| skeleton prune | spur_ratio 1.0, support_min_px 6 | `config/organs.json` | skeleton branches |
| attachment / continuation | blade touch 1.0 w, max gap 6.0 w; base touch 1.5 w, max gap 12.0 w, line share 0.5; continuation gap 15, angle 60°, width ratio 2.0; tie share 0.8 | `config/organs.json` | owner-line pipeline only |
| front/back | min overlap 20 px, ring 3.0 w, ring min 12 px, **min depth diff share 0.2** (owner's 20 % rule) | `config/organs.json` | `ordering_candidate` labelled with the rule; raw difference always exported |
| K2 inference | crop long side 2048, imgsz 1280; confidence / keypoint-visibility cuts: **no existing app value** | `CONTRACT_K2.md` | O4 |

## 10. Contract corrections (prompt section 14)

| # | Correction | Resolution |
|---|---|---|
| 1 | binary mask quality → continuous | `mask_ok` removed; `mask_quality` group with continuous values; the 0.43 rule kept and labelled, plus the note that it tests solidity |
| 2 | dry run | not run in R0; request in section 13 |
| 3 | projected vs physical | all geometry named and documented as projected; no physical field exists in 0.2 |
| 4 | area normalisation | `area_px / pot_width_px²`; lengths `/ pot_width_px`; unresolved without a pot box |
| 5 | provenance propagation | wrapper `source[]` / group `_meta.source[]`; derived-from-model ⇒ `is_proposal: true` |
| 6 | ids | `leaf_local_id`, `petiole_local_id` photo-local; `persistent_leaf_id` reserved, always `null` |
| 7 | Alocasia-only | `status: not_alocasia`, nothing else extracted; method O3 |
| 8 | coverage vs accuracy | separate files and sections (7.1 / 7.2) |
| 9 | reproducibility per source | section 7.3; `model_files[].reproducibility` |
| 10 | skeleton vs anatomy | `measurement_type: geometric_skeleton`; `midrib_candidate` unresolved in v1 |
| 11 | depth gradient vs curvature | limits written in `_meta.limits` of every depth group; no field named curvature or normal in the depth block |
| 12 | dense arrays | table in section 2 |

Failure codes used: the ten existing ones (`no_canopy_box, no_pot_box, no_petiole_found, occluded, outside_frame, border_mask, mask_low_convexity, model_unavailable, timeout, not_alocasia`) plus the six the owner approved on 2026-12-06 (O17): `no_leaf_box, no_leaf_mask, no_owner_lines, not_in_file, no_calibration, not_requested` — 16 in the schema.

## 11. Open choices for the owner

Owner answers, 2026-12-06 (the option table below is the R0 text, kept for the option wording):

| # | Answer |
|---|---|
| O0 | everything under `model2/` (code, runs, arrays) |
| O3 | caller flag only |
| O4 | K2 `final.pt` used in place, sha256 recorded, `unregistered`; keypoint scores exported, no visibility cut chosen |
| O14 | values exported, rule flagged (`values_withheld_reason`) |
| O17 | all six codes added |
| O18 | Roboflow called only when the key is in the environment (not set in the dry run → `model_unavailable`) |
| O19 | option A: the three 2026-12-02 phone photos |
| O1 | group `_meta` (b) — decided 2026-12-06 after the variants were measured (`runs/261206_raw_extract/report_tables.md`) |
| O2 | contour N = 128, curvature smoothing 2 % |
| O13 | no grid: axis profiles only (tip-to-base, margin-to-centre, left / right) |
| O9 | crop margin 0 %; no canopy box → no dense arrays (colour maps), no K2 (the owner keeps "K2 only on a canopy box") |
| O8 | extended: L, a, b, dE, shading, chroma, hue at full resolution (7 maps) |
| O7 | DINOv2 embedding in extended |
| O11 | skeleton scalars stay in core |
| O15 | all four texture families (GLCM, LBP, Moran + variogram, gradient) in extended |
| O12 | candidates only, `chosen` null |
| O5 | `no_pot_box` until a pot box source exists |
| O6 | PlantCV not used in raw_extract; a comparison in a separate environment is wanted later (the install still needs approval then) |
| O10 | owner states the 603 human leaf masks are hand polygons → mask metrics are measurable on those 35 photos (not run yet) |
| O16 | 175-photo coverage run on Kaggle, private dataset (each upload still needs approval) |
| other | the stopped canopy dry run is not rerun; the shelf photo is for later; app integration (`FARM_RAW_EXTRACT`, default off) is the next step; the 8 plant groups of the 21 photos are confirmed (`runs/261206_raw_extract_photos1/groups.md`) |
| still placeholders | `lobe_axis_share`, `depth_sample_max_px`, `depth_hist_bins`, `tip_base_bins`, `centre_margin_bins` (`provenance.switches`) |

| # | Choice | Options |
|---|---|---|
| O0 | Where things live | (a) everything under `model2/` — contract here, later code `model2/raw_extract/`, runs `model2/runs/261206_raw_extract/` (assumed for this R0); (b) the prompt's paths `phone_analysis/raw_extract/` + `runs/261206_raw_extract/`, `model2/` holding only the contract. Separately: dense arrays (i) inside the run folder on OneDrive or (ii) under `C:/homefarm_data/homefarm_c_work/raw_extract/` with only JSON / CSV in the run folder |
| O1 | Value wrapper | (a) full wrapper on every value; (b) **group `_meta`** (unit / source / type once per group) + full wrapper only on keypoints, associations, unresolved values and values whose provenance differs from the group; (c) compact everywhere + a separate `provenance_map.json`. The schema accepts all three |
| O2 | Resampled contour N and curvature smoothing | N = 64 / 128 / 256; smoothing window as a fraction of N (e.g. 1 %, 2 %, 5 %) — or export curvature at several scales |
| O3 | How `not_alocasia` is judged | (a) caller flag only (the app already knows the crop of a pot); (b) no canopy and no leaf box from the Alocasia detectors ⇒ `not_alocasia` (cheap, but an Alocasia close-up the detector misses would be mislabelled); (c) zero-shot CLIP (ViT-B/32 already cached, 577 MB; needs a similarity cut chosen by the owner and its own check); (d) a/b combined with the raw evidence exported |
| O4 | K2 use | (a) use `final.pt` from its current location, sha256 recorded, labelled `unregistered`; (b) register it in `models/registry.json` first (a protected-file change that needs approval); (c) leave K2 out of v1 (`petioles: []`, `model_unavailable`). Also: which K2 detection confidence and which keypoint-confidence → visibility mapping (K3 scoring is pending; options: export scores only and visibility 1 for every predicted point / a cut chosen after K3) |
| O5 | Pot box source and `leaf_offset` normalisation | (a) accept `no_pot_box` everywhere until canopy v2 gives pot boxes; (b) caller may pass a pot box; (c) label pot boxes first. And: export `leaf_offset` only in its existing canopy-box normalisation, or add a pot-normalised copy when a pot box exists |
| O6 | PlantCV | (a) not used (recommended by the audit: no missing function); (b) owner approves an install in a separate test env to compare outputs |
| O7 | DINOv2 embedding | off / extended only / which input (masked leaf crop vs box crop) |
| O8 | Dense colour maps | (a) L, a, b, dE, shading as float16 in the canopy crop; (b) also hue and chroma; (c) only pixels inside leaf masks; (d) half resolution; (e) no maps, statistics only |
| O9 | Crop for arrays | margin 0 / 5 % / 10 % of the canopy box; when there is no canopy box: union of leaf boxes + margin, or the full photo, or no arrays |
| O10 | The 603 human leaf masks | owner states how they were drawn (hand polygon vs smart polygon / SAM-assisted). If hand-drawn → mask metrics become measurable on 35 photos; if SAM-assisted → listed as not measurable |
| O11 | Skeleton scalars tier | core or extended |
| O12 | Leaf–petiole link | (a) candidates only, `chosen` always null; (b) reuse the existing `config/organs.json` attachment thresholds as an `existing_rule`; (c) a new rule after labels exist |
| O13 | Regional grid | 3 × 3 / 4 × 4 / 5 × 5 in the tip-axis frame; or profiles only |
| O14 | Withheld leaves (border, solidity < 0.43, < 200 px) | (a) raw_extract withholds the same values as the app; (b) exports the values with the rule flagged and `values_withheld_reason` set, so a later layer decides |
| O15 | Texture / spatial descriptors | which of GLCM, LBP, Moran's I, variogram, gradients enter the dry run for timing; none is recommended before timing |
| O16 | 175-photo coverage run (≈ 45–90 min estimate) | PC (owner waives the 10-minute rule for this run) / Kaggle private dataset (upload approval needed) / a subset on the PC |
| O17 | Extra failure codes | candidates: `no_leaf_box`, `no_leaf_mask` (masks switched off), `no_owner_lines` (pipeline_lean), `not_in_file` (EXIF field absent), `no_calibration`, `not_requested` (tier). Without them these cases must reuse the nearest existing code or a free-text `detail` |
| O18 | Roboflow stage in raw_extract | call it when the key is in the environment / never call from raw_extract (stage = `model_unavailable`) |
| O19 | Dry-run photo set | section 13 |

## 12. Limits of single-image phenotyping (stated in the schema description and the report)

1. Every length, area and angle is a projection; it changes with camera distance, tilt and leaf pose. Nothing is in cm.
2. Pot-relative values are image-scale proxies, and today mostly unavailable (no pot boxes).
3. Only visible surfaces are measured. Occluded leaf parts, hidden petioles and the far side of the plant do not exist in the output; counts are "visible leaves detected".
4. Relative depth is unitless, per-photo, model-estimated; it is not metric depth, curvature or surface normals, and is not comparable between photos.
5. Colour is corrected without a reference chart; absolute values still depend on light and phone processing. Own-reference deviation cannot see a uniformly changed leaf.
6. Masks, boxes, keypoints, depth and stage are model proposals; everything derived from them inherits that status.
7. A mask skeleton is not venation; a geometric axis is not the midrib; a derived tip can sit on a basal lobe.
8. Leaf ids are photo-local; one photo cannot establish that a leaf is the same leaf as in another photo.
9. `leaf_offset` is not a lean; `pipeline_lean` exists only where the owner drew lines; both are image-plane quantities with unknown camera tilt.
10. Accuracy can be stated only for the few items with human labels (section 7); for the rest only coverage and repeatability.

## 13. Dry-run approval request (not run)

Purpose: measure runtime, RAM, file sizes, float16 error and reproducibility per tier, and produce overlays. Needs P1–P3 code to exist first, so the request is for **approval to implement, then run on 3 photos**.

| | Option A | Option B |
|---|---|---|
| Photos | the three 2026-12-02 phone photos in `data/phone/alocasia_2026-12-02/raw/` (`…_01_leaf_silver`, `…_02_whole_oblique`, `…_03_leaf_variegated`; 2576 × 2576) | one of those close-ups (`…_02_whole_oblique`) + one owner-line photo (`ph0116`, has pipeline lean) + one shelf photo (IMG_7222, ≈ 40 leaves) |
| Why | timings directly comparable with the 12-02/12-03 records | covers the three situations: no canopy box, owner lines, many leaves |
| Limit | the app found no canopy box on them → K2, `leaf_offset`, canopy crops stay unresolved; little of the new code is exercised | timings not directly comparable with earlier records |

Loaded in the dry run: canopy v14, leaf v14, SAM 2.1 base+ (323.6 MB, on disk), Depth Anything V2 Small (cached), K2 `final.pt` (19.9 MB, per O4), DINOv2 small (cached, only if O7 allows). No download, no install, no training, no upload. Roboflow per O18.
Expected time: < 5 min in total for both tiers, each photo twice (reproducibility). Expected peak RAM ≈ 2–3.5 GB *(estimate)*.
Expected disk use: core < 5 MB in total; extended ≈ 30–60 MB (A) or ≈ 50–100 MB (B); overlays ≈ 10–20 MB. Written to the location chosen in O0.

**Stop point: nothing further is done until the owner approves.**
