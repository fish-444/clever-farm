"""From photos and leaf masks to `photo_quality.csv`, `leaf_features.csv` and `plant_summary.csv` for one phone session.

Two branches (Step 3 rev 2): every number is read from the sRGB working image made by `preprocess`
(a lossless PNG: orientation applied, colour profile converted to sRGB, nothing else). A model may
have been given an enhanced copy (`segcopy`); this tool never reads it.

Masks (`--masks`):
- `human`: the masks the owner approved on the Step 2 pages. Foliage: every usable mask of
  `foliage_leaf_mask`. Tomato: the `whole_leaflet` masks of `tomato_leaf_check`.
- a model name from `models/registry.json` (for example `h2_tomato`): that model's proposals of the
  session. A model without a version in the registry is refused (exit 4).

Per leaf, one instance at a time: mask clean-up (opening, closing, holes filled, minimum area), for
model-sourced tomato masks the leaflet filters (elongation, image border, low score), then the
measurement pixels (edge band, clipped, dark and glare pixels left out), colour statistics, histograms,
shape and GLCM texture. Which plant a leaf belongs to, and whether it is measured, follows
`analysis.mode`; a leaf that is not measured keeps its row with `kept = dropped:<reason>` and no values.
All parameters come from the config and are written to `runs/<run_id>/CONTRACT.md` before anything is
computed. `runs/<run_id>/report.json` holds the counts.

Tables: `paths.photo_quality_csv` (one row per photo; recorded only, never used to drop, correct or
rank a photo), `paths.canopy_features_csv` (one row per canopy per photo), `paths.leaf_features_csv`,
`paths.plant_summary_csv` (only for a plant with a `plant_id`). Re-running a session with the same
masks replaces its rows. The change-over-time columns of the plant table are recomputed on every run.
Every number is an estimate from photos: pixels only (no mm), colour not corrected.

Addendum of 2026-11-23: the analysis scope comes from the photo's class (`scope.analysis_mode`); the
group is the owner's, per canopy, and decides the leaf model and the variegation split; a foliage
canopy without a group has canopy-level features only; `foliage_whole` photos are snapshots (no
plant_id, no change values).

Use: python -m phone_analysis.features --config config/config.json --session <dir or id> --masks human
"""

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from phone_analysis import centre_plant, colour, common, ingest, labels, masks, preprocess, quality, scope, segcopy, sources, texture
from phone_analysis.common import EXIT_BAD_CONFIG, EXIT_OK, ToolError
from phone_analysis.ingest import UNKNOWN_PLANT

TOOL = "features"
TASK_OF_CROP = {"foliage": "foliage_leaf_mask", "tomato": "tomato_leaf_check"}
STAT_KEYS = colour.STAT_KEYS
EXIF_KEYS = ["lens_model", "focal_length_mm", "focal_length_35mm", "iso", "exposure_time_s", "f_number",
             "white_balance_mode", "date_time_original"]
QUALITY_KEYS = ["brightness_mean", "brightness_std", "brightness_hist", "brightness_hist_bins", "clipped_low_share", "clipped_high_share",
                "glare_share", "blur_laplacian_var", "noise_std_background", "background_px", "illuminant_r", "illuminant_g",
                "illuminant_b", "illuminant_label"]
PHOTO_IDS = ["photo_class", "phone_make", "phone_model"]  # COMMON section 3: the photo level, with session_id, photo_id, date_time
TRAY_IDS = ["tray_id", "tray_group"]                      # the plant / canopy level, with plant_id, canopy_id, is_centre
QUALITY_COLUMNS = (["session_id", "photo_id", "date_time"] + PHOTO_IDS + ["source_format", "source_profile", "profile_converted", "source_bit_depth",
                    "width", "height"] + EXIF_KEYS + QUALITY_KEYS + ["flags", "value_status", "run_id"])
SHAPE_KEYS = ["area_px", "area_frac", "length_px", "width_px", "aspect", "perimeter_px", "convex_area_px", "solidity", "eccentricity",
              "orientation_deg", "circularity", "centroid_x", "centroid_y", "dist_from_canopy_centre_px", "dir_from_canopy_centre_deg",
              "dist_from_image_centre_frac", "area_px_raw", "area_px_clean", "length_px_raw", "length_px_clean"]
PIXEL_KEYS = ["n_px_colour", "excluded_edge_px", "excluded_glare_px", "excluded_clipped_px", "excluded_dark_px"]
TEXTURE_KEYS = [f"glcm_{name}" for name in texture.PROPERTIES]
CANOPY_SHAPE_KEYS = ["box_x1", "box_y1", "box_x2", "box_y2", "area_px", "area_frac", "dist_from_image_centre_frac", "overlap_px",
                     "leaf_count", "leaf_union_area_px", "truss_count_visible", "baseline_area_px"]
CHANGE_KEYS = ["area_ratio_first", "leaf_count_diff_first", "dE_first_uncorrected", "dE_prev_uncorrected"]
CANOPY_COLUMNS = (["session_id", "photo_id", "date_time"] + PHOTO_IDS + ["crop", "plant_id", "canopy_id", "is_centre"] + TRAY_IDS + ["kept",
                   "canopy_group", "group_source", "leaf_model", "mask_source", "model_name", "model_version", "model_status",
                   "colour_level", "analysis_mode"] + CANOPY_SHAPE_KEYS + STAT_KEYS + ["n_px_colour"] + CHANGE_KEYS
                  + ["change_reason", "flags", "value_status", "run_id"])
LEAF_COLUMNS = (["session_id", "photo_id", "date_time"] + PHOTO_IDS + ["plant_id", "crop"] + TRAY_IDS + ["cultivar", "group", "canopy_group",
                 "group_source", "leaf_model", "leaf_id", "leaf_stage",
                 "canopy_id", "is_centre", "kept", "mask_source", "model_name", "model_version", "model_status", "colour_level",
                 "analysis_mode"] + SHAPE_KEYS + STAT_KEYS
                + [f"pattern_{k}" for k in STAT_KEYS] + ["pattern_n_px"] + [f"green_{k}" for k in STAT_KEYS] + ["green_n_px"]
                + ["a_rel", "b_rel", "g_rel", "exg_rel", "pattern_fraction"] + PIXEL_KEYS + ["hist_hsv_h", "hist_a", "hist_b"]
                + TEXTURE_KEYS + ["flags", "value_status", "run_id"])
PLANT_COLUMNS = ["session_id", "plant_id", "photo_id", "canopy_id", "is_centre", "crop", "photo_class", "phone_make", "tray_id", "tray_group",
                 "cultivar", "group", "mask_source", "model_name",
                 "model_version", "model_status", "colour_level", "analysis_mode", "photos", "leaves_used", "L_med", "a_med", "b_med",
                 "C_med", "h_med", "g_norm_med", "exg_med", "pattern_fraction_med", "removed_min_area", "removed_elongation",
                 "removed_border", "removed_low_score", "cleanup_change_large", "dropped_centre_plant", "leaf_count", "leaf_count_keep",
                 "leaf_count_keep_reason", "manual", "phone_model", "light", "dE_prev_uncorrected", "dE_prev_session", "dE_reason",
                 "dE_first_uncorrected", "leaf_count_diff_first", "first_session", "first_reason", "value_status", "run_id"]
REQUIRED = {"mask": ("kernel_mode", "min_area_px", "min_area_frac", "cleanup_change_share"),
            "tomato_filters": ("max_elongation", "drop_border_touching", "min_sam_score"),
            "pixels": ("edge_band_px", "clip_high", "clip_low", "dark_v_max", "glare_v_min", "glare_s_max"),
            "variegation": ("single_tone_max_dE", "kmeans_iterations", "kmeans_max_px"),
            "histogram": ("hsv_h_bins", "ab_bins", "ab_range"), "texture": ("levels", "distances_px", "angles_deg")}
KERNEL_KEYS = {"fixed_px": ("open_px", "close_px"), "proportional": ("open_share", "close_share")}


def parameters(config: dict) -> dict:
    """The `thresholds.leaf_colour` block; a missing or null value stops the tool with the keys named."""
    cfg = config["thresholds"]["leaf_colour"]
    needed = {block: list(keys) for block, keys in REQUIRED.items()}
    needed["mask"] += KERNEL_KEYS.get((cfg.get("mask") or {}).get("kernel_mode"), ())
    missing = [f"thresholds.leaf_colour.{block}.{key}" for block, keys in needed.items() for key in keys
               if (cfg.get(block) or {}).get(key) is None]
    if missing:
        raise ToolError(EXIT_BAD_CONFIG, "config value not set (null), fill: " + ", ".join(missing), missing_keys=missing)
    if cfg["mask"]["kernel_mode"] not in KERNEL_KEYS:
        raise ToolError(EXIT_BAD_CONFIG, f"thresholds.leaf_colour.mask.kernel_mode must be one of {sorted(KERNEL_KEYS)}")
    return cfg


def registry_model(config: dict, name: str) -> dict:
    """The registry entry of a model. Rows of a model without a version cannot be written (COMMON rule 6)."""
    path = common.repo_path(config["paths"]["model_registry"])
    entries = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    entry = next((e for e in entries if e.get("name") == name), None)
    if entry is None:
        raise ToolError(EXIT_BAD_CONFIG, f"model {name!r} is not in the registry {path}", registered=[e.get("name") for e in entries])
    if not entry.get("version"):
        raise ToolError(EXIT_BAD_CONFIG, f"model {name!r} has no version in the registry; a model-sourced row needs one")
    return entry


def model_status(config: dict, entry: dict) -> str:
    """`below_gate` / `passed_gate` from the H2 check when it gave a verdict, else the registry status."""
    path = common.repo_path(config["paths"]["leaf_features_csv"]).parent / "h2_check.json"
    if entry["name"] == "h2_tomato" and path.is_file():
        verdict = json.loads(path.read_text(encoding="utf-8")).get("gate", {}).get("verdict")
        if verdict in ("pass", "fail"):
            return "passed_gate" if verdict == "pass" else "below_gate"
    return entry.get("status") or "unscored"


def prepare_mask(polygons: list, img_size: tuple[int, int], cfg: dict, tomato_filters: bool, score: float | None) -> dict:
    """Clean ONE instance mask and apply the filters.

    -> {"mask", "offset", "shape" (cleaned), "raw_shape", "kernel": (open_px, close_px), "change_large": bool,
        "removed": None or the step's name}.
    Order: opening, closing, hole filling (one instance at a time), minimum area, then (tomato,
    model-sourced) elongation, image border, low score. Raw and cleaned sizes are both kept, because
    opening cuts thin parts (leaf tips, the petiole side).
    """
    m, f = cfg["mask"], cfg["tomato_filters"]
    open_px, close_px = masks.kernel_sizes(sum(masks.polygon_area(p) for p in polygons), m)
    raw, offset = masks.crop_mask(polygons, img_size, max(open_px, close_px) + 2)
    raw_shape = masks.shape(raw)
    mask = masks.clean(raw, open_px, close_px)
    shape = masks.shape(mask)
    change = abs(shape["area_px"] - raw_shape["area_px"]) / raw_shape["area_px"] if raw_shape["area_px"] else 0.0
    removed = None
    if masks.too_small(shape["area_px"], img_size, m["min_area_px"], m["min_area_frac"]):
        removed = "min_area"
    elif tomato_filters:
        if shape["elongation"] is not None and shape["elongation"] > f["max_elongation"]:
            removed = "elongation"
        elif f["drop_border_touching"] and masks.touches_border(mask, offset, img_size):
            removed = "border"
        elif score is not None and score < f["min_sam_score"]:
            removed = "low_score"
    return {"mask": mask, "offset": offset, "shape": shape, "raw_shape": raw_shape, "kernel": (open_px, close_px),
            "change_large": change > m["cleanup_change_share"], "removed": removed}


def shape_fields(prepared: dict, img_size: tuple[int, int], canopy_box: list | None) -> dict:
    """The shape columns of one leaf, in photo pixels (centroid and distances use the photo's coordinates)."""
    shape, raw, (left, top) = prepared["shape"], prepared["raw_shape"], prepared["offset"]
    out = {k: shape.get(k) for k in ("area_px", "length_px", "width_px", "perimeter_px", "convex_area_px", "solidity", "eccentricity",
                                     "orientation_deg", "circularity")}
    out.update(area_frac=shape["area_px"] / (img_size[0] * img_size[1]), aspect=shape["elongation"],
               area_px_raw=raw["area_px"], area_px_clean=shape["area_px"], length_px_raw=raw["length_px"], length_px_clean=shape["length_px"])
    if shape["centroid_x"] is None:
        return out
    cx, cy = shape["centroid_x"] + left, shape["centroid_y"] + top
    out.update(centroid_x=cx, centroid_y=cy,
               dist_from_image_centre_frac=math.hypot(cx - img_size[0] / 2, cy - img_size[1] / 2) / (math.hypot(*img_size) / 2))
    if canopy_box is not None:
        dx, dy = cx - (canopy_box[0] + canopy_box[2]) / 2, cy - (canopy_box[1] + canopy_box[3]) / 2
        out.update(dist_from_canopy_centre_px=math.hypot(dx, dy), dir_from_canopy_centre_deg=math.degrees(math.atan2(dy, dx)) % 360)
    return out


def measure(rgb: np.ndarray, prepared: dict, group: str | None, cfg: dict) -> dict:
    """Colour, histogram and texture values of one kept leaf. `rgb`: the sRGB working image (H x W x 3).

    -> row fields, plus `_cc` = the values used for comparisons (the green part of a two-tone variegated
    leaf, else the whole leaf) and `_flags`."""
    mask, (left, top) = prepared["mask"], prepared["offset"]
    crop = rgb[top:top + mask.shape[0], left:left + mask.shape[1]]
    variegated = group == "variegated"
    keep, excluded = colour.usable_pixels(crop, mask, cfg["pixels"], glare=not variegated)
    pixels = crop[keep]
    row = {**colour.stats(pixels), **excluded, **colour.histograms(pixels, cfg["histogram"]),
           **texture.features(cv2.cvtColor(np.ascontiguousarray(crop), cv2.COLOR_RGB2GRAY), keep, cfg["texture"])}
    row["n_px_colour"] = row.pop("n_px")
    flags = []
    if variegated:
        flags.append("glare_rule_clipped_only")
        split = colour.variegation_split(pixels, cfg["variegation"])
        if split["tone"] == "two_tone":
            row.update(colour.stats(pixels[split["pattern"]], "pattern_"))
            row.update(colour.stats(pixels[~split["pattern"]], "green_"))
            row["pattern_fraction"] = split["pattern_fraction"]
            flags.append("variegation_split_assumed")
        else:
            flags.append("single_tone")
    elif group is None:
        flags.append("group_missing")
    prefix = "green_" if row.get("pattern_fraction") is not None else ""
    row["_cc"] = {**{k: row.get(f"{prefix}{k}_med") for k in ("L", "a", "b", "C", "h")},
                  "g": row.get(f"{prefix}g_norm_mean"), "exg": row.get(f"{prefix}exg_mean")}
    row["_pixels"] = pixels  # for the canopy-level colour (the union of its leaves' measurement pixels)
    if row["n_px_colour"] == 0:
        flags.append("no_usable_pixels")
    row["_flags"] = flags
    return row


# ------------------------------------------------------------------------------------------ mask sources
def human_objects(config: dict, photo: dict, centre_params: dict, mode: str) -> tuple[list[dict], dict] | None:
    """Approved masks of one photo from its human answer. None when there is no finished answer."""
    task = TASK_OF_CROP[photo["crop"]]
    path = labels.human_dir(config, task) / f"{photo['source_id']}__{photo['stem']}.json"
    if not path.is_file():
        return None
    answer = json.loads(path.read_text(encoding="utf-8"))
    if not answer.get("done"):
        return None
    resolved = labels.usable(answer, centre_params, mode)
    objects = [o for o in resolved["objects"] if task != "tomato_leaf_check" or o.get("verdict") == "whole_leaflet"]
    return objects, {"flag": resolved["centre_plant_flag"], "img_size": tuple(answer["img_size"]),
                     "canopies": {c["id"]: {"box": c["box"], "canopy_group": c["canopy_group"], "group_source": c["group_source"],
                                            **{k: c["centre_plant"][k] for k in ("kept", "is_centre")}} for c in resolved["canopies"]},
                     "not_approved": len(resolved["objects"]) - len(objects) + resolved["unjudged"] + resolved["excluded"]}


def owner_groups(config: dict, photo: dict, doc: dict) -> tuple[dict, str | None]:
    """The owner's group of each canopy of a proposal, from the foliage human answer of the photo.

    A proposal canopy is matched to a human canopy either because the proposal was made from the saved
    canopy (`human_id`) or because the human canopy came from this proposal (`from_proposal`).
    -> ({proposal canopy id: (group, source)}, the whole-photo shortcut or None). A model never sets a group."""
    path = labels.human_dir(config, "foliage_leaf_mask") / f"{photo['source_id']}__{photo['stem']}.json"
    if photo["crop"] != "foliage" or not path.is_file():
        return {}, None
    answer = json.loads(path.read_text(encoding="utf-8"))
    photo_group = answer.get("photo_group") if answer.get("photo_group") in labels.GROUPS else None
    human = {o["id"]: o for o in answer["objects"] if o["cls"] == "canopy" and o.get("verdict") not in labels.EXCLUDED}
    by_proposal = {o.get("from_proposal"): o for o in human.values() if o.get("from_proposal")}
    groups = {}
    for obj in doc["objects"]:
        if obj["cls"] == "canopy":
            match = human.get(obj.get("human_id")) or by_proposal.get(obj["id"])
            groups[obj["id"]] = labels.canopy_group(match, photo_group) if match else (None, None)
    return groups, photo_group


def model_objects(config: dict, photo: dict, model_name: str, centre_params: dict, mode: str, image) -> tuple[list[dict], dict] | None:
    """The masks of one photo from the proposals of the named model. None when there is no such proposal.

    The plant of each mask is decided again here, under the photo's analysis scope (a proposal file may
    have been written under another one); `image` (PIL) is needed for the focus filter. The group of a
    canopy is the owner's (`owner_groups`), never the model's."""
    path = photo["source_dir"] / "proposals" / TASK_OF_CROP[photo["crop"]] / f"{photo['stem']}.json"
    if not path.is_file():
        return None
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc["provider"]["name"] != model_name:
        return None
    groups, photo_group = owner_groups(config, photo, doc)
    chosen = centre_plant.select(doc["objects"], tuple(doc["img_size"]), centre_params, image, mode)
    objects, canopies = [], {}
    for obj, decision in zip(doc["objects"], chosen["decisions"]):
        canopy_id = None if decision["canopy"] is None else doc["objects"][decision["canopy"]]["id"]
        if obj["cls"] == "canopy":
            group, source = groups.get(obj["id"], (None, None))
            canopies[obj["id"]] = {"box": obj["box"], "canopy_group": group, "group_source": source, "kept": decision["kept"],
                                   "is_centre": decision["is_centre"]}
        elif obj.get("polygons"):
            group, source = groups.get(canopy_id, (None, None)) if canopy_id else ((photo_group, "owner_photo_shortcut") if photo_group else (None, None))
            shown = {"kept": decision["kept"], "reason": decision["reason"], "is_centre": decision["is_centre"], "canopy_id": canopy_id}
            objects.append({**obj, "group": group, "group_source": source, "centre_plant": shown})
    return objects, {"flag": chosen["flag"], "img_size": tuple(doc["img_size"]), "not_approved": 0, "canopies": canopies}


def baseline_area(rgb: np.ndarray, box: list) -> int | None:
    """Colour-threshold baseline of a foliage canopy: pixels of the canopy box above the Otsu threshold of ExG.

    For comparison only (Step 3 rev 2, section 4): it never replaces a model mask. Not run on tomato, whose
    trichomes push the leaf colour towards grey (COMMON section 2)."""
    x1, y1, x2, y2 = max(0, int(box[0])), max(0, int(box[1])), int(math.ceil(box[2])), int(math.ceil(box[3]))
    crop = rgb[y1:y2, x1:x2]
    if crop.size == 0:
        return None
    exg = colour.vegetation_indices(crop.reshape(-1, 3))["exg"].reshape(crop.shape[:2])
    scaled = np.clip((exg + 1.0) / 3.0 * 255.0, 0, 255).astype(np.uint8)  # ExG lies in [-1, 2]
    threshold, _ = cv2.threshold(scaled, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return int((scaled > threshold).sum())


# ------------------------------------------------------------------------------------------ tables
def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".") if abs(value) < 1000 else f"{value:.1f}"
    return str(value)


def read_table(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_table(path: Path, columns: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({c: _text(row.get(c)) for c in columns})


def replace_rows(old: list[dict], new: list[dict], session_id: str, mask_source: str, model_name: str) -> list[dict]:
    """Old rows without this session's rows from the same mask source, plus the new ones."""
    kept = [r for r in old if not (r["session_id"] == session_id and r["mask_source"] == mask_source
                                   and r["model_name"] == (model_name or ""))]
    return kept + new


def _number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def comparable(reference: dict | None, current: dict, missing: str) -> str | None:
    """Why two plant rows cannot be compared, or None. Phone model and light must be known and equal, and
    the mask model version equal: otherwise a difference could come from the camera, the room or the model."""
    if current["plant_id"] == UNKNOWN_PLANT:
        return "plant_unknown"
    if reference is None:
        return missing
    for key in ("phone_model", "light"):
        a, b = (reference.get(key) or "").strip(), (current.get(key) or "").strip()
        if not a or not b or "mixed" in (a, b):
            return f"{key}_unknown"
        if a != b:
            return f"{key}_differs"
    if (reference.get("model_version") or "") != (current.get("model_version") or ""):
        return "model_version_differs"
    return None


def delta_e_gate(previous: dict | None, current: dict, missing: str = "no_previous_session") -> tuple[float | None, str | None]:
    """dE2000 between two plant rows, or None with the reason it is not comparable."""
    reason = comparable(previous, current, missing)
    if reason:
        return None, reason
    lab_a = [_number(previous.get(k)) for k in ("L_med", "a_med", "b_med")]
    lab_b = [_number(current.get(k)) for k in ("L_med", "a_med", "b_med")]
    if None in lab_a or None in lab_b:
        return None, "no_colour_values"
    return colour.delta_e2000(lab_a, lab_b), None


def recompute_over_time(rows: list[dict]) -> None:
    """Fill the change-over-time columns of every plant row.

    Sessions of a plant are ordered by session id.
    - against the previous session: `dE_prev_uncorrected`, `dE_prev_session`, `dE_reason`;
    - against the plant's first session (the deployment baseline): `dE_first_uncorrected`,
      `leaf_count_diff_first`, `first_session`, `first_reason`;
    - "keep" mode (alocasia-farm): a drop in the leaf count is taken as occlusion, so `leaf_count_keep`
      only goes up. `manual` stays false (no manual edits here).
    A value is null, with the reason, when phone model, mask model version or light differ or are
    unknown. A plant with `plant_id` = unknown cannot be followed across dates: everything is null.
    All of these come from uncorrected colour; white balance, distance and light can move them.
    """
    series = defaultdict(list)
    for row in rows:
        series[(row["plant_id"], row["mask_source"], row["model_name"] or "")].append(row)
    for (plant_id, _, _), plant_rows in series.items():
        plant_rows.sort(key=lambda r: (r["session_id"], r.get("photo_id") or "", r.get("canopy_id") or ""))
        previous, first, keep = None, None, None
        for row in plant_rows:
            value, reason = delta_e_gate(previous, row)
            row["dE_prev_uncorrected"], row["dE_reason"] = value, reason
            row["dE_prev_session"] = previous["session_id"] if previous is not None and plant_id != UNKNOWN_PLANT else None
            if first is None and plant_id != UNKNOWN_PLANT:
                row.update(dE_first_uncorrected=None, leaf_count_diff_first=None, first_session=None, first_reason="is_first_session")
            else:
                value, reason = delta_e_gate(first, row, "no_first_session")
                count_reason = comparable(first, row, "no_first_session")
                counts = (_number(first.get("leaf_count")) if first else None, _number(row.get("leaf_count")))
                row.update(dE_first_uncorrected=value, first_reason=reason,
                           first_session=first["session_id"] if first is not None and plant_id != UNKNOWN_PLANT else None,
                           leaf_count_diff_first=None if count_reason or None in counts else int(counts[1] - counts[0]))
            count = _number(row.get("leaf_count"))
            if plant_id == UNKNOWN_PLANT or count is None:
                row["leaf_count_keep"] = None
                row["leaf_count_keep_reason"] = "plant_unknown" if plant_id == UNKNOWN_PLANT else "no_leaf_count"
            else:
                keep = count if keep is None else max(keep, count)
                row["leaf_count_keep"], row["leaf_count_keep_reason"] = int(keep), None
            row["manual"] = False
            if plant_id != UNKNOWN_PLANT:
                previous = row
                first = first or row


def _median(values: list) -> float | None:
    values = [v for v in values if v is not None]
    return float(np.median(values)) if values else None


def _same(values: list[str]) -> str:
    distinct = {v.strip() for v in values if v and v.strip()}
    return distinct.pop() if len(distinct) == 1 else ("mixed" if distinct else "")


# ------------------------------------------------------------------------------------------ run
def contract_text(run_id: str, session_id: str, entry: dict | None, config: dict, cfg: dict, centre: dict, gate, scope_now: dict) -> str:
    def block(title: str, values: dict) -> str:
        return f"\n## {title}\n\n" + "\n".join(f"- `{k}`: {json.dumps(v)}" for k, v in values.items() if not k.startswith("_")) + "\n"

    model = "human-approved masks" if entry is None else f"model `{entry['name']}` version `{entry['version']}` (registry status `{entry.get('status')}`)"
    return (f"# CONTRACT — {run_id}\n\nDeclared before the run; not changed after seeing results (COMMON rule 5).\n\n"
            f"- Tool: `phone_analysis.features`, session `{session_id}`, masks: {model}.\n"
            f"- Status of the values below: `{cfg.get('status')}` (config `thresholds.leaf_colour`). They are engineering values "
            "proposed in Step 3 without a source; they are not tuned on results.\n"
            "- Two branches: every number is read from the sRGB working PNG (orientation applied, colour profile converted to sRGB, "
            "nothing else). The segmentation copy below is model input only.\n"
            "- Colour level: `uncorrected`. Areas and lengths in pixels. Every number is an estimate.\n"
            "- Group (variegated / non_variegated): the owner's, per canopy. A foliage canopy without a group gets canopy-level "
            "features only (`group_unknown`) and no leaf rows. The variegation split is decided by the canopy's group.\n"
            "- A canopy that is not the centre one, and every canopy of a `foliage_whole` photo, has no plant_id; `foliage_whole` "
            "photos are snapshots without change-over-time values.\n"
            f"- Tomato leaf-check gate (`thresholds.tomato_leaf_check.max_not_a_leaf_share`): {json.dumps(gate)}"
            + (" — not confirmed by the owner: shares are reported without a verdict.\n" if gate is None else "\n")
            + block("Analysis scope (cli --mode, else dev_override, else mode_by_class)", scope_now)
            + block("Mask clean-up (one instance at a time: opening, closing, fill holes, minimum area)", cfg["mask"])
            + block("Tomato leaflet filters (model-sourced tomato masks only)", cfg["tomato_filters"])
            + block("Measurement pixels (edge band, clipped, dark, glare)", cfg["pixels"])
            + block("Variegation split (method: assumed)", cfg["variegation"]) + block("Histograms", cfg["histogram"])
            + block("GLCM texture", cfg["texture"]) + block("Photo quality", config["quality"])
            + block("Segmentation copy (model input only)", {"clahe": config["segcopy"]["clahe"], "median": config["segcopy"]["median"]})
            + block("Centre-plant rule", centre)
            + "\n## Not in this run\n\n- Any colour or scale correction.\n- Canopy masks: a canopy is its box; its colour is read "
              "from the measurement pixels of its kept leaves (a definition made without COMMON rev 6).\n"
              "- `truss_count_visible`, `area_ratio_first` and `g_rel_diff_first` (left empty).\n")


def canopy_row(base: dict, canopy_id: str, canopy: dict, kept: bool, others: list, leaves: list[dict], rgb: np.ndarray,
               img_size: tuple[int, int], crop: str, snapshot: bool) -> dict:
    """One row of `canopy_features.csv`. A canopy is its box; its colour is the measurement pixels of its kept leaves.

    kept: measured in this scope (the centre canopy, or every canopy in `all_canopies`). A canopy that is not
    measured keeps its row with `kept = dropped:not_centre` and no values."""
    x1, y1, x2, y2 = canopy["box"]
    row = {**base, "canopy_id": canopy_id, "is_centre": canopy["is_centre"], "canopy_group": canopy["canopy_group"],
           "group_source": canopy["group_source"], "leaf_model": scope.leaf_model(crop, canopy["canopy_group"]),
           "kept": "kept" if kept else "dropped:not_centre",
           # the change columns of this table stay empty: a snapshot has none, an identified plant has them in plant_summary.csv
           "change_reason": scope.SNAPSHOT_REASON if snapshot else ("in_plant_summary" if base.get("plant_id") else "plant_unknown")}
    flags = []
    if crop == "foliage" and canopy["canopy_group"] is None:
        flags.append("group_unknown")
    if kept:
        overlap = 0.0
        for ox1, oy1, ox2, oy2 in others:
            overlap += max(0.0, min(x2, ox2) - max(x1, ox1)) * max(0.0, min(y2, oy2) - max(y1, oy1))
        pixels = [leaf["_pixels"] for leaf in leaves if len(leaf["_pixels"])]
        stats = colour.stats(np.concatenate(pixels) if pixels else np.zeros((0, 3), np.uint8))
        row.update({"box_x1": x1, "box_y1": y1, "box_x2": x2, "box_y2": y2, "area_px": (x2 - x1) * (y2 - y1),
                    "area_frac": (x2 - x1) * (y2 - y1) / (img_size[0] * img_size[1]),
                    "dist_from_image_centre_frac": math.hypot((x1 + x2) / 2 - img_size[0] / 2, (y1 + y2) / 2 - img_size[1] / 2) / (math.hypot(*img_size) / 2),
                    "overlap_px": overlap, "leaf_count": len(leaves), "leaf_union_area_px": sum(leaf["area_px"] for leaf in leaves),
                    "baseline_area_px": baseline_area(rgb, canopy["box"]) if crop == "foliage" else None,
                    **{k: stats[k] for k in STAT_KEYS}, "n_px_colour": stats["n_px"]})
        if not leaves and "group_unknown" not in flags:
            flags.append("no_leaf_masks")
    row["flags"] = ";".join(flags)
    return row


def run(args: argparse.Namespace) -> tuple[int, dict]:
    config = common.load(args.config)
    cfg = parameters(config)
    centre = {k: v for k, v in config["thresholds"]["centre_plant"].items() if not k.startswith("_")}
    kind, session_dir = sources.resolve(config, args.session)
    if kind != "phone":
        raise ToolError(EXIT_BAD_CONFIG, f"--session must be a phone session, got a {kind} source")
    session_id = session_dir.name
    entry = None if args.masks == "human" else registry_model(config, args.masks)
    mask_source, model_name = ("human", "") if entry is None else ("model", entry["name"])
    status = "" if entry is None else model_status(config, entry)
    gate = config["thresholds"]["tomato_leaf_check"]["max_not_a_leaf_share"]
    scope.analysis_mode(config, None, args.mode)  # a wrong --mode stops here, before anything is written

    run_id = args.run_id or f"{datetime.now():%y%m%d_%H%M%S}_features_{session_id}_{args.masks}"
    run_dir = common.repo_path(config["paths"]["runs_root"]) / run_id
    if (run_dir / "CONTRACT.md").exists():
        raise ToolError(EXIT_BAD_CONFIG, f"run folder already has a CONTRACT.md: {run_dir}")
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "CONTRACT.md").write_text(contract_text(run_id, session_id, entry, config, cfg, centre, gate, scope.describe(config, args.mode)),
                                         encoding="utf-8", newline="\n")
    rows_csv = {r["photo_id"]: r for r in ingest.read_rows(session_dir / "photos.csv")}
    common_fields = {"mask_source": mask_source, "model_name": model_name, "model_version": "" if entry is None else entry["version"],
                     "model_status": status, "colour_level": "uncorrected", "value_status": "estimate", "run_id": run_id}

    leaf_rows, canopy_rows, quality_rows, removed, skipped = [], [], [], defaultdict(Counter), []
    counts = Counter()
    modes_used = Counter()
    plants = defaultdict(lambda: {"photos": set(), "leaves": [], "dropped": 0, "change_large": 0, "per_photo_kept": Counter(),
                                  "phone": [], "make": [], "light": []})
    for photo in sources.phone_photos(session_dir):
        if photo["path"] is None:
            skipped.append({"photo_id": photo["photo_id"], "reason": photo["missing"]})
            continue
        try:
            prepared_photo = preprocess.prepare(config, session_id, photo["path"])
            rgb = preprocess.read_rgb(prepared_photo["png"])
        except Exception as exc:  # listed, not dropped silently
            skipped.append({"photo_id": photo["photo_id"], "reason": f"unreadable: {type(exc).__name__}: {exc}"})
            continue
        img_size = (rgb.shape[1], rgb.shape[0])
        mode, _ = scope.analysis_mode(config, photo["photo_class"], args.mode)
        snapshot = scope.is_snapshot(photo["photo_class"])
        found = (human_objects(config, photo, centre, mode) if entry is None
                 else model_objects(config, photo, model_name, centre, mode, Image.fromarray(rgb)))
        canopies = found[1]["canopies"] if found else {}
        background = None
        if canopies:  # noise is measured outside every canopy box
            background = np.ones(rgb.shape[:2], bool)
            for canopy in canopies.values():
                x1, y1, x2, y2 = canopy["box"]
                background[max(0, int(y1)):int(math.ceil(y2)), max(0, int(x1)):int(math.ceil(x2))] = False
        phone = rows_csv[photo["photo_id"]]["phone_model"] or prepared_photo["exif"].get("phone_model") or ""
        make = rows_csv[photo["photo_id"]]["phone_make"] or prepared_photo["exif"].get("make") or ""
        level_ids = {"photo_class": photo["photo_class"], "phone_make": make, "phone_model": phone}
        quality_rows.append({"session_id": session_id, "photo_id": photo["photo_id"], "date_time": photo["date_time"], **level_ids,
                             **{k: prepared_photo[k] for k in ("source_format", "source_profile", "profile_converted", "source_bit_depth",
                                                               "width", "height")},
                             **{k: prepared_photo["exif"].get(k) for k in EXIF_KEYS},
                             **quality.measure(rgb, cfg["pixels"], int(config["quality"]["brightness_bins"]), background),
                             "flags": ";".join(prepared_photo["flags"]), "value_status": "estimate", "run_id": run_id})
        if found is None:
            skipped.append({"photo_id": photo["photo_id"], "reason": "no finished human answer" if entry is None else f"no {model_name} proposal"})
            continue
        objects, info = found
        modes_used[mode] += 1
        photo_fields = {"session_id": session_id, "photo_id": photo["photo_id"], "date_time": photo["date_time"], "crop": photo["crop"],
                        **level_ids, "tray_id": photo["tray_id"], "tray_group": photo["tray_group"], "analysis_mode": mode, **common_fields}
        identified = (not snapshot) and photo["plant_id"] and photo["plant_id"] != UNKNOWN_PLANT

        def key_of(decision: dict) -> tuple:
            """The plant a leaf is booked on: the photo's plant when it is the centre one, else an unidentified
            neighbour (one per photo and canopy). A leaf of no canopy is booked on the photo's plant."""
            if decision["is_centre"] or decision["canopy_id"] is None:
                return (photo["plant_id"] if identified else UNKNOWN_PLANT, "" if identified else photo["photo_id"],
                        "" if identified else (decision["canopy_id"] or ""), True)
            return (UNKNOWN_PLANT, photo["photo_id"], decision["canopy_id"], False)

        photo_rows, kept_by_canopy = [], defaultdict(list)
        for obj in objects:
            decision = obj["centre_plant"]
            group = obj.get("group") if photo["crop"] == "foliage" else "n/a"
            if photo["crop"] == "foliage" and group not in labels.GROUPS:
                counts["leaves_of_canopies_without_group"] += 1  # addendum D2: no leaf model is run, no leaf row is written
                continue
            leaf_model = scope.leaf_model(photo["crop"], group)
            if model_name.startswith("foliage_") and leaf_model != model_name:
                counts["leaves_routed_to_another_model"] += 1  # each canopy goes to the model of its own group
                continue
            plant_key = key_of(decision)
            prepared = prepare_mask(obj["polygons"], img_size, cfg, tomato_filters=entry is not None and photo["crop"] == "tomato",
                                    score=obj.get("score"))
            if prepared["removed"]:
                removed[plant_key][prepared["removed"]] += 1
                continue
            plant = plants[plant_key]
            plant["photos"].add(photo["photo_id"])
            plant["phone"].append(phone)
            plant["make"].append(make)
            plant["light"].append(rows_csv[photo["photo_id"]]["light"])
            plant.setdefault("photo", photo)
            row = {**photo_fields, "plant_id": photo["plant_id"] if identified and decision["is_centre"] else (None if snapshot else UNKNOWN_PLANT),
                   "canopy_id": decision["canopy_id"], "is_centre": decision["is_centre"], "cultivar": photo["cultivar"], "group": group,
                   "canopy_group": group if photo["crop"] == "foliage" else None, "group_source": obj.get("group_source"),
                   "leaf_model": leaf_model, "leaf_id": obj["id"], "leaf_stage": obj.get("stage"),
                   **shape_fields(prepared, img_size, (canopies.get(decision["canopy_id"]) or {}).get("box"))}
            flags = ["multi_part"] if prepared["shape"]["parts"] > 1 else []
            if prepared["change_large"]:
                flags.append("cleanup_change_large")
                plant["change_large"] += 1
            if photo["crop"] == "tomato":
                flags.append("trichome_grey")  # COMMON section 2: trichomes push tomato leaf colour towards grey; indices are still reported
            if info["flag"]:
                flags.append(info["flag"])
            if decision["kept"]:
                row["kept"] = "kept"
                measured = measure(rgb, prepared, group if photo["crop"] == "foliage" else None, cfg)
                flags += [f for f in measured.pop("_flags") if not (f == "group_missing" and photo["crop"] == "tomato")]
                row.update(measured)
                plant["per_photo_kept"][photo["photo_id"]] += 1
                plant["leaves"].append(row)
                kept_by_canopy[decision["canopy_id"]].append(row)
            else:
                row["kept"] = f"dropped:{decision['reason']}"
                row = {k: v for k, v in row.items() if k not in SHAPE_KEYS}  # a dropped leaf keeps its row and no values
                plant["dropped"] += 1
            row["flags"] = ";".join(flags)
            photo_rows.append(row)
        # relative values: each kept leaf against the median of its own canopy in the same photo
        for kept in kept_by_canopy.values():
            for axis, column in (("a", "a_rel"), ("b", "b_rel"), ("g", "g_rel"), ("exg", "exg_rel")):
                middle = _median([r["_cc"][axis] for r in kept])
                for r in kept:
                    r[column] = None if middle is None or r["_cc"][axis] is None else r["_cc"][axis] - middle
        leaf_rows += photo_rows
        for canopy_id, canopy in canopies.items():
            others = [c["box"] for other, c in canopies.items() if other != canopy_id]
            canopy_rows.append(canopy_row({**photo_fields, "plant_id": photo["plant_id"] if identified and canopy["is_centre"] else None},
                                          canopy_id, canopy, canopy["kept"], others, kept_by_canopy.get(canopy_id, []), rgb, img_size,
                                          photo["crop"], snapshot))
        for r in photo_rows:
            r.pop("_pixels", None)  # the pixel arrays were only needed for the canopy colour of this photo

    plant_rows = []
    for plant_key, plant in plants.items():
        if plant_key[0] == UNKNOWN_PLANT:
            continue  # written only for a plant with a plant_id; other canopies are summarised in canopy_features.csv
        photo = plant["photo"]
        groups = Counter(r["group"] for r in plant["leaves"] if r["group"])
        plant_rows.append({
            "session_id": session_id, "plant_id": plant_key[0], "photo_id": plant_key[1], "canopy_id": plant_key[2], "is_centre": plant_key[3],
            "crop": photo["crop"], "photo_class": photo["photo_class"], "cultivar": photo["cultivar"],
            "group": groups.most_common(1)[0][0] if groups else ("n/a" if photo["crop"] == "tomato" else ""),
            **common_fields, "analysis_mode": _same([r["analysis_mode"] for r in plant["leaves"]]),
            "photos": len(plant["photos"]), "leaves_used": len(plant["leaves"]),
            **{f"{k}_med": _median([r["_cc"][k] for r in plant["leaves"]]) for k in ("L", "a", "b", "C", "h")},
            "g_norm_med": _median([r["_cc"]["g"] for r in plant["leaves"]]), "exg_med": _median([r["_cc"]["exg"] for r in plant["leaves"]]),
            "pattern_fraction_med": _median([r.get("pattern_fraction") for r in plant["leaves"]]),
            **{f"removed_{k}": removed[plant_key][k] for k in ("min_area", "elongation", "border", "low_score")},
            "cleanup_change_large": plant["change_large"], "dropped_centre_plant": plant["dropped"],
            "leaf_count": max(plant["per_photo_kept"].values()) if plant["per_photo_kept"] else 0,
            "phone_model": _same(plant["phone"]), "phone_make": _same(plant["make"]), "tray_id": photo["tray_id"],
            "tray_group": photo["tray_group"], "light": _same(plant["light"])})

    leaf_path = common.repo_path(config["paths"]["leaf_features_csv"])
    plant_path = common.repo_path(config["paths"]["plant_summary_csv"])
    quality_path = common.repo_path(config["paths"]["photo_quality_csv"])
    canopy_path = common.repo_path(config["paths"]["canopy_features_csv"])
    all_leaves = replace_rows(read_table(leaf_path), leaf_rows, session_id, mask_source, model_name)
    all_leaves.sort(key=lambda r: (r["session_id"], r["photo_id"], r["mask_source"], r["model_name"] or "", r["leaf_id"]))
    all_canopies = replace_rows(read_table(canopy_path), canopy_rows, session_id, mask_source, model_name)
    all_canopies.sort(key=lambda r: (r["session_id"], r["photo_id"], r["mask_source"], r["model_name"] or "", r["canopy_id"]))
    all_plants = replace_rows(read_table(plant_path), plant_rows, session_id, mask_source, model_name)
    recompute_over_time(all_plants)
    all_plants.sort(key=lambda r: (r["session_id"], r["plant_id"], r.get("photo_id") or "", r.get("canopy_id") or "", r["mask_source"],
                                   r["model_name"] or ""))
    all_quality = [r for r in read_table(quality_path) if r["session_id"] != session_id] + quality_rows
    all_quality.sort(key=lambda r: (r["session_id"], r["photo_id"]))
    write_table(leaf_path, LEAF_COLUMNS, all_leaves)
    write_table(canopy_path, CANOPY_COLUMNS, all_canopies)
    write_table(plant_path, PLANT_COLUMNS, all_plants)
    write_table(quality_path, QUALITY_COLUMNS, all_quality)

    by_stage = {}
    for stage in ("shoot", "mature", "old"):
        members = [r for r in leaf_rows if r.get("leaf_stage") == stage and r["kept"] == "kept"]
        if members:
            by_stage[stage] = {"leaves": len(members), **{f"{k}_med": _median([r["_cc"][k] for r in members]) for k in ("L", "a", "b", "C", "h")}}
    total_removed = Counter()
    for removed_counts in removed.values():
        total_removed.update(removed_counts)
    by_crop = defaultdict(Counter)
    for plant_key, removed_counts in removed.items():
        by_crop[plants[plant_key]["photo"]["crop"] if plant_key in plants and "photo" in plants[plant_key] else "unknown"].update(removed_counts)
    result = {"run_id": run_id, "session_id": session_id, "masks": args.masks, "analysis_modes": dict(modes_used),
              "analysis_scope": scope.describe(config, args.mode), "model_status": status or None,
              "photos_in_quality_table": len(quality_rows),
              "photos_used": len({name for p in plants.values() for name in p["photos"]}), "photos_skipped": skipped,
              "leaf_rows": len(leaf_rows), "kept": sum(r["kept"] == "kept" for r in leaf_rows),
              "dropped_centre_plant": sum(r["kept"] != "kept" for r in leaf_rows),
              "canopy_rows": len(canopy_rows), "canopies_group_unknown": sum("group_unknown" in r["flags"] for r in canopy_rows),
              "leaves_of_canopies_without_group": counts["leaves_of_canopies_without_group"],
              "leaves_routed_to_another_model": counts["leaves_routed_to_another_model"],
              "removed_by_filter": dict(total_removed), "removed_by_filter_per_crop": {k: dict(v) for k, v in by_crop.items()},
              "cleanup_change_large": sum("cleanup_change_large" in (r.get("flags") or "") for r in leaf_rows),
              "plant_rows": len(plant_rows), "by_stage": by_stage,
              "variegation_split": "assumed method, not checked against human-marked variegation; decided by the canopy's group",
              "segmentation_copy": segcopy.describe(config["segcopy"]), "colour_level": "uncorrected",
              "leaf_features_csv": leaf_path.as_posix(), "canopy_features_csv": canopy_path.as_posix(),
              "plant_summary_csv": plant_path.as_posix(), "photo_quality_csv": quality_path.as_posix(),
              "contract": (run_dir / "CONTRACT.md").as_posix()}
    common.write_json(run_dir / "report.json", result)
    return EXIT_OK, result


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser(TOOL, "Photo quality, leaf colour, shape and texture features of one phone session.")
    parser.add_argument("--session", required=True, help="phone session: a folder or its id")
    parser.add_argument("--masks", required=True, help="'human' or a model name from models/registry.json")
    parser.add_argument("--run-id", help="folder name under runs/; default: time stamp + session + masks")
    parser.add_argument("--mode", choices=centre_plant.MODES, help="analysis scope; overrides analysis.dev_override and mode_by_class")
    return common.run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
