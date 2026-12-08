"""raw_extract: one Alocasia photo -> schema 0.2 record + arrays (model2/CONTRACT.md).

Wraps the existing code paths (v14 boxes, SAM 2.1 masks, leaf_deviation v2.1, K2 petiole points, leaf_offset,
pipeline_lean, Depth Anything V2 Small) and adds geometry / statistics from measures.py. It measures; it never
judges: no verdict, no class from a threshold, no chosen association. Values marked "dry-run placeholder" in
provenance.switches are NOT owner decisions.

CLI:  python -I extract.py --photo PHOTO --out DIR [--tier core|extended] [--not-alocasia] [--plant-id ID]
"""
import argparse
import hashlib
import json
import os
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
MODEL2, REPO = HERE.parent, HERE.parent.parent
APP = REPO / "alocasiafarm" / "alocasia-farm"
for _p in (MODEL2, REPO, APP):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))

from raw_extract import measures as M  # noqa: E402

SCHEMA = MODEL2 / "raw_extract.schema.json"
_REFINE_CFG = json.loads((MODEL2 / "mask_refine" / "refine_config.json").read_text(encoding="utf-8"))
MODEL2_REFINE = _REFINE_CFG["model2_default"]


def refined_masks(predictor, rgb, leaves) -> list:
    """Owner setting (refine_config.json model2_default): SAM steps 1-2-3, dense CRF, step 4. -> [(mask, step-1 SAM
    score)] like SamLeafMasker.masks; the overlap rule (step 5, score) stays with the caller as before."""
    import torch
    from mask_refine import refine
    s = MODEL2_REFINE
    H, W = rgb.shape[:2]
    boxes = [(b["x1"], b["y1"], b["x2"], b["y2"]) for b in leaves]
    bnds = [refine.box_bounds(b, H, W) for b in boxes]
    key = (s["neg"], s["band"][0], s["band"][1], s["k"])
    with torch.inference_mode():
        predictor.set_image(rgb)
        rs = refine.run_type(predictor, boxes, H, W, negs=(s["neg"],), bands_k=((tuple(s["band"]), s["k"]),),
                             seed=_REFINE_CFG["band_seed"], keep_prob=True)
    masks = refine.crf_masks(rgb, [r["p123"][key] for r in rs], bnds, _REFINE_CFG["crf"]["params"][s["crf"]],
                             _REFINE_CFG["crf"]["guard_prob"])
    masks = [refine.fill_small_holes(m, b, _REFINE_CFG["hole_fill_max_px"]["value"]) for m, b in zip(masks, bnds)]
    return [(m, r["score1"]) for m, r in zip(masks, rs)]
K2_WEIGHTS = Path("C:/homefarm_data/homefarm_c_work/petiole_kp/output/out/weights/final.pt")   # owner O4: used in place, unregistered
G4_WEIGHTS = Path("C:/homefarm_data/homefarm_c_work/organ_g4r3/output/final.pt")   # owner 2026-12-06: petiole line model, used in place, unregistered
G4_LONG_SIDE = 1024                                                                  # as scored in runs/261201_organ_g4r3/CONTRACT.md
G4_SRC = "G4 organ_axial U-Net/ResNet-34 g4r3 final.pt (unregistered), whole photo"
K2 = {"max_side": 2048, "imgsz": 1280, "conf": 0.05, "iou": 0.7, "max_det": 100, "names": ("base", "mid", "junction", "tip")}
DINO = {"id": "facebook/dinov2-small", "revision": "ed25f3a31f01632728cabb09d1542f84ab7b0056"}
EDGE_TOUCH_PX = 2            # existing rule, homefarm_ext.EDGE_TOUCH_PX (that module needs fastapi, so the value is repeated here)
# Owner decisions of 2026-12-06 (CONTRACT.md section 11): O2 contour 128 / smoothing 2 %, O13 no grid (axis profiles only),
# O9 crop margin 0 and no arrays without a canopy box. The other keys are still dry-run placeholders.
OWNER_CHOSEN = ("contour_n", "curvature_smooth_frac", "grid", "crop_margin")
PLACEHOLDER = {"contour_n": 128, "curvature_smooth_frac": 0.02, "lobe_axis_share": 0.5, "grid": 0, "crop_margin": 0.0,
               "depth_sample_max_px": 20000, "depth_hist_bins": 16, "tip_base_bins": 10, "centre_margin_bins": 5}
FORBIDDEN = ("yellow", "brown", "pale", "abnormal", "healthy", "diseased")
SAM_SRC, DEPTH_SRC = "sam2.1_base_plus box prompt", "depth_anything_v2_small"


def sha(b) -> str:
    return hashlib.sha256(b).hexdigest()


def meta(mtype, source, proposal=True, **kw) -> dict:
    return {"measurement_type": mtype, "source": list(source), "is_proposal": proposal, **kw}


def unres(code, source=(), **kw) -> dict:
    return {"_meta": meta("unresolved", source, False, unresolved_reason=code, **kw)}


def wrapped_null(code, source=()) -> dict:
    return {"value": None, "measurement_type": "unresolved", "source": list(source), "is_proposal": False, "unresolved_reason": code}


def point(xy, wh, source, mtype="derived", origin="derived", score=None, reason=None, derived=None) -> dict:
    """xy None -> visibility 0 and no coordinates. Visibility 1 = inferred: nothing here is checked against a person."""
    p = {"visibility": 0 if xy is None else 1, "source": list(source), "measurement_type": "unresolved" if xy is None else mtype,
         "origin": origin, "is_proposal": True}
    if xy is not None:
        p.update(x=round(float(xy[0]), 1), y=round(float(xy[1]), 1), x_norm=round(float(xy[0]) / wh[0], 5), y_norm=round(float(xy[1]) / wh[1], 5))
    else:
        p["unresolved_reason"] = reason
    if score is not None:
        p["model_score"] = round(float(score), 4)
    if derived is not None:
        p["derived"] = derived
    return p


def box(b, wh, source) -> dict:
    xyxy = [float(b[k]) for k in ("x1", "y1", "x2", "y2")]
    return {"xyxy": M.r(xyxy, 1), "xyxy_norm": M.r([xyxy[0] / wh[0], xyxy[1] / wh[1], xyxy[2] / wh[0], xyxy[3] / wh[1]], 5),
            "score": M.r(b.get("conf"), 4), "source": [source], "is_proposal": True}


class Clock(dict):
    @contextmanager
    def __call__(self, name):
        t = time.perf_counter()
        yield
        self[name] = self.get(name, 0.0) + time.perf_counter() - t


class Store:
    """Arrays that go to npz files next to raw.json; ref() returns the array_ref that goes into the record."""

    def __init__(self):
        self.files = {}

    def ref(self, file, key, arr, source, tier="core", **kw) -> dict:
        arr = np.ascontiguousarray(arr)
        self.files.setdefault(file, {})[key] = arr
        return {"file": file, "key": key, "shape": list(arr.shape), "dtype": str(arr.dtype), "sha256": sha(arr.tobytes()),
                "source": list(source), "is_proposal": True, "tier": tier, **kw}

    def packed(self, file, key, mask, source, tier="core", **kw) -> dict:
        how = "bool H x W, np.packbits row-major; np.unpackbits(a)[:h*w].reshape(h, w)"
        kw["normalisation"] = how + ("; " + kw["normalisation"] if kw.get("normalisation") else "")
        return self.ref(file, key, np.packbits(mask), source, tier, unpacked_shape=list(mask.shape), **kw)


class Models:
    """Every model, loaded once per process. Order matters: transformers before SAM (SAM's vendored tqdm breaks it)."""

    def __init__(self, dino: bool = True, clock: Clock | None = None):
        os.environ.setdefault("HF_HUB_OFFLINE", "1")          # cached revisions only: no download, no remote call
        clock = self.load_s = clock if clock is not None else Clock()
        from phone_analysis import common
        from phone_analysis.providers import depth
        self.config = common.load(REPO / "config" / "config.json")
        self.organs = json.loads((REPO / "config" / "organs.json").read_text(encoding="utf-8"))
        with clock("load_depth"):
            self.depth = depth.make(self.organs["depth"]["model"], self.organs["depth"]["threads"])
        self.dino = None
        if dino:
            with clock("load_dinov2"):
                from transformers import AutoImageProcessor, AutoModel
                self.dino = (AutoImageProcessor.from_pretrained(DINO["id"], revision=DINO["revision"]),
                             AutoModel.from_pretrained(DINO["id"], revision=DINO["revision"]).eval())
        with clock("load_boxes"):
            from providers import phone_analysis as pa
            self.pa, self.det = pa, pa.LocalV14Detector()
        with clock("load_k2"):
            from ultralytics import YOLO
            self.k2, self.k2_sha = YOLO(str(K2_WEIGHTS)), sha(K2_WEIGHTS.read_bytes())
        with clock("load_g4"):
            import torch
            from phone_analysis.kaggle import organ_axial_kernel as g4
            self.g4_code, self.g4 = g4, g4.build_model(pretrained=False)
            self.g4.load_state_dict(torch.load(G4_WEIGHTS, map_location="cpu"))
            self.g4.eval()
            self.g4_sha = sha(G4_WEIGHTS.read_bytes())
        with clock("load_sam"):
            from providers import leaf_mask
            self.sam = leaf_mask.SamLeafMasker()

    def files(self) -> list:
        d = self.organs["depth"]["model"]
        out = [{"role": "canopy_box" if m.name == self.pa.CANOPY_MODEL else "leaf_box", "name": f"{m.name} {m.version}",
                "sha256": m.info.get("sha256"), "licence": str(m.info.get("licence") or m.info.get("license") or "see models/registry.json"),
                "reproducibility": "local_deterministic"} for m in self.det.models]
        out += [{"role": "leaf_mask", "name": self.sam.model_name, "sha256": self.sam.weights_sha256, "licence": "Apache-2.0",
                 "reproducibility": "local_deterministic"},
                {"role": "relative_depth", "name": d["id"], "sha256": None, "revision": d["revision"], "licence": d.get("licence", "Apache-2.0"),
                 "reproducibility": "local_deterministic"},
                {"role": "petiole_keypoints", "name": "K2 yolo11-pose final.pt (unregistered)", "sha256": self.k2_sha, "path": K2_WEIGHTS.as_posix(),
                 "licence": "AGPL-3.0 (Ultralytics)", "reproducibility": "local_deterministic"},
                {"role": "petiole_line_probability", "name": "G4 organ_axial U-Net g4r3 final.pt (unregistered)", "sha256": self.g4_sha,
                 "path": G4_WEIGHTS.as_posix(), "licence": "own code; encoder torchvision ResNet-34 (BSD-3-Clause)", "reproducibility": "local_deterministic"}]
        if self.dino:
            out.append({"role": "embedding", "name": DINO["id"], "sha256": None, "revision": DINO["revision"], "licence": "Apache-2.0",
                        "reproducibility": "local_deterministic"})
        return out


def code_version() -> str:
    return sha(b"".join(p.read_bytes() for p in sorted(HERE.glob("*.py")) if p.name != "dryrun.py"))


# ---------------------------------------------------------------------------------------------------------- per leaf
def colour_blocks(rgb, corr, mask, params, tip, base, grid, corr_src):
    """Existing leaf_deviation.measure (v2.1) + statistics of its own pixels. -> (groups dict, ctx or None)."""
    from phone_analysis import colour, leaf_deviation as ld, plant_state
    out = ld.measure(rgb, mask, params, return_maps=True)
    src = [f"leaf_deviation {out['version']}", SAM_SRC]
    if not out["measured"]:
        why = [f"existing rule: {out.get('reason')} (leaf_deviation.measure, < 50 measured px)"]
        return {k: {"_meta": meta("unresolved", src, False, unresolved_reason=None, limits=why)}
                for k in ("colour_absolute", "colour_own_reference", "colour_regional", "excluded_pixel_frac")}, None
    mp = out["_maps"]
    x0, y0 = (int(v) for v in mp["origin_xy"])
    ys, xs = mp["ys"], mp["xs"]
    px, py = xs + x0, ys + y0
    assert len(mp["L_corr"]) == len(ys) == len(mp["tn"]) == len(mp["dn"]) == len(mp["code"]), "leaf_deviation maps changed shape"
    lab_s = colour.srgb_to_lab(rgb[py, px])                    # as measured: uncorrected sRGB, then the shading surface removed from L*
    L_raw = lab_s[:, 0].copy()
    lab_s[:, 0] = mp["L_corr"]
    ref = np.asarray(out["reference_lab"], np.float64)
    de = plant_state.delta_e2000_to(lab_s, ref)
    lab_p = colour.srgb_to_lab(corr[py, px])                   # photometric correction (correct.py), no shading removal
    chroma, hue = colour.chroma_hue(lab_p)
    chan = lambda a, names: {n: M.pcts(a[:, i], 2) for i, n in enumerate(names)}
    absolute = {"_meta": meta("derived", src + [corr_src], units={"rgb": "8-bit sRGB", "lab": "CIELAB D65", "hue": "deg, atan2(b*, a*)"},
                              limits=["uncalibrated camera: values are comparable only under the same device and light"]),
                "n_pixels_used": int(len(ys)), "percentile_levels": list(M.P9),
                "rgb_original_percentiles": chan(rgb[py, px], "RGB"), "rgb_photometric_corrected_percentiles": chan(corr[py, px], "RGB"),
                "lab_photometric_corrected_percentiles": chan(lab_p, "Lab"), "chroma_percentiles": M.pcts(chroma, 2), **M.hue_stats(hue)}
    sh = out["shading"]
    own = {"_meta": meta("derived", src, units={"de2000": "CIEDE2000 to this leaf's own reference"},
                         limits=["reference = this leaf's own pixels: a leaf that changed colour evenly shows no difference"]),
           "own_ref_lab_median": M.r(ref, 2), "percentile_levels": list(M.P9), "de2000_percentiles": M.pcts(de, 3),
           "lab_shading_removed_percentiles": chan(lab_s, "Lab"),
           "shading_surface": {"order": int(params["shading"]["degree"]), "coef_1_x_y_x2_xy_y2": sh["coef_1_x_y_x2_xy_y2"],
                               "L_std_before": sh["L_std_before"], "L_std_after": sh["L_std_after"],
                               "fit_rmse_L": M.r(np.sqrt(np.mean((L_raw - mp["surface"]) ** 2)), 3), "applied": True}}
    fr = M.frame(tip, base)
    _, s = M.ts(px, py, fr)
    nt, nd = PLACEHOLDER["tip_base_bins"], PLACEHOLDER["centre_margin_bins"]
    h, w = mp["mask"].shape
    regional = {"_meta": meta("derived", src, limits=["tip / base are the narrower / wider end of the mask axis, not anatomy",
                                                      "left / right = sign across the tip axis in the image, not leaf anatomy"]),
                "tip_to_base": M.binned(np.minimum((mp["tn"] * nt).astype(int), nt - 1), nt, lab_s, de),
                "margin_to_centre": M.binned(np.minimum((mp["dn"] * nd).astype(int), nd - 1), nd, lab_s, de),
                "left_right": M.binned((s > 0).astype(int), 2, lab_s, de)}
    if grid:  # owner (O13): profiles only; a grid is still measurable through the `placeholder` argument
        regional[f"grid_{grid}x{grid}_row_major"] = M.binned(np.minimum(ys * grid // h, grid - 1) * grid + np.minimum(xs * grid // w, grid - 1),
                                                             grid * grid, lab_s, de)
    n = out["mask_px"]
    excluded = {"_meta": meta("derived", src, units={"edge_band": "share of mask px", "clipped": "share of mask px", "dark_pixel_rule": "share of mask px",
                                                     "pattern_or_sheen": "share of measured px", "shade_or_dark": "share of measured px"},
                              existing_rule="thresholds.leaf_colour.pixels + leaf_deviation thresholds (config/plant_state.json), unchanged",
                              limits=["reported as excluded shares only; never merged into any other measure"]),
                "mask_px": n, "measured_px": out["measured_px"], "edge_band": M.r(out["excluded_edge_px"] / n, 4),
                "clipped": M.r(out["excluded_clipped_px"] / n, 4), "dark_pixel_rule": M.r(out["excluded_dark_px"] / n, 4),
                "pattern_or_sheen": out["fractions"]["pattern_or_sheen"], "shade_or_dark": out["fractions"]["shade_or_dark"]}
    ctx = {"px": px, "py": py, "lab": lab_s.astype(np.float32), "de": de.astype(np.float32), "surface": mp["surface"].astype(np.float32),
           "pattern_or_sheen": mp["code"] == ld.CODE["pattern_or_sheen"], "shade_or_dark": mp["code"] == ld.CODE["shade_or_dark"]}
    return {"colour_absolute": absolute, "colour_own_reference": own, "colour_regional": regional, "excluded_pixel_frac": excluded}, ctx


def depth_block(native, xs, ys, wh, photo_stats, points, tier, tn=None):
    from phone_analysis.providers import depth
    step = int(np.ceil(np.sqrt(len(xs) / PLACEHOLDER["depth_sample_max_px"]))) or 1
    sel = (xs % step == 0) & (ys % step == 0) if step > 1 else np.ones(len(xs), bool)   # deterministic lattice subsample
    at = lambda xy: depth.bilinear(native, depth.photo_to_native(xy, wh, native.shape))
    v = at(np.stack([xs[sel], ys[sel]], 1))
    lo, hi = photo_stats["min"], photo_stats["max"]
    g = {"_meta": meta("proposal", [DEPTH_SRC, SAM_SRC], units={"rel_depth": "relative inverse depth, model units, larger = nearer"},
                       coordinate_system="depth_native",
                       limits=["relative depth of one photo: not metric, not comparable between photos without the photo normalisation",
                               "monocular model output: a proposal, never ground truth"]),
         "n_samples": int(sel.sum()), "sample_step_px": step,
         "rel_depth_mean": M.r(v.mean(), 4), "rel_depth_median": M.r(np.median(v), 4), "rel_depth_std": M.r(v.std(), 4),
         "rel_depth_min": M.r(v.min(), 4), "rel_depth_max": M.r(v.max(), 4), "percentile_levels": list(M.P9), "rel_depth_percentiles": M.pcts(v, 4),
         "histogram_photo_range": np.histogram(v, bins=PLACEHOLDER["depth_hist_bins"], range=(lo, hi))[0].tolist()}
    for name, xy in points.items():
        g[f"depth_at_{name}"] = M.r(at([xy])[0], 4) if xy is not None else None
    g["tip_minus_base"] = M.r(g["depth_at_tip"] - g["depth_at_base"], 4) if None not in (g["depth_at_tip"], g["depth_at_base"]) else None
    if tier == "extended" and tn is not None:
        b = np.minimum((tn[sel] * 10).astype(int), 9)
        n = np.bincount(b, minlength=10)
        g["profile_tip_to_base_mean"] = M.r(np.where(n > 0, np.bincount(b, weights=v, minlength=10) / np.maximum(n, 1), np.nan), 4)
    return g


def texture_block(rgb, mask_c, off, cfg, clock):
    """Extended tier. Candidates of O15, each timed separately. Grey = OpenCV luma of the uncorrected crop."""
    from phone_analysis import texture
    oy, ox = off
    grey = cv2.cvtColor(np.ascontiguousarray(rgb[oy:oy + mask_c.shape[0], ox:ox + mask_c.shape[1]]), cv2.COLOR_RGB2GRAY)
    g = {"_meta": meta("derived", ["phone_analysis.texture (GLCM)", "skimage LBP", "raw_extract.measures", SAM_SRC],
                       limits=["image texture of the visible surface incl. venation, pattern, sheen and shadow; no meaning attached"])}
    with clock("texture_glcm"):
        g.update({k: M.r(v, 5) for k, v in texture.features(grey, mask_c, cfg).items()})
    with clock("texture_lbp"):
        g["lbp_uniform_r1_p8_hist"] = M.lbp_hist(grey, mask_c)
    f = grey.astype(np.float32)
    with clock("texture_moran_variogram"):
        g["spatial"] = M.lag_stats(f, mask_c)
    with clock("texture_gradient"):
        g["gradient_magnitude_percentiles"] = M.gradient_pcts(f, mask_c)
    return g


def embed(dino, rgb_crop) -> np.ndarray:
    import torch
    processor, model = dino
    with torch.inference_mode():
        return model(**processor(images=rgb_crop, return_tensors="pt")).last_hidden_state[0, 0].numpy().astype(np.float16)


def colour_maps(leaf_ctx, crop, kinds=("L", "a", "b", "de2000", "shading_surface", "chroma", "hue"), step=1, masks=True) -> dict:  # owner O8: 7 maps
    """Maps of every measured leaf pixel inside crop (x0, y0, x1, y1), float16, NaN elsewhere; `step` 2 = every 2nd pixel."""
    x0, y0, x1, y1 = crop
    out = {k: np.full((y1 - y0, x1 - x0), np.nan, np.float32) for k in kinds}
    flags = {k: np.zeros((y1 - y0, x1 - x0), bool) for k in ("valid", "pattern_or_sheen", "shade_or_dark")}
    for c in leaf_ctx:
        if c is None:
            continue
        inside = (c["px"] >= x0) & (c["px"] < x1) & (c["py"] >= y0) & (c["py"] < y1)
        yy, xx = c["py"][inside] - y0, c["px"][inside] - x0
        src = {"L": c["lab"][:, 0], "a": c["lab"][:, 1], "b": c["lab"][:, 2], "de2000": c["de"], "shading_surface": c["surface"],
               "chroma": np.hypot(c["lab"][:, 1], c["lab"][:, 2]), "hue": np.degrees(np.arctan2(c["lab"][:, 2], c["lab"][:, 1])) % 360}
        for k in kinds:
            out[k][yy, xx] = src[k][inside]
        flags["valid"][yy, xx] = True
        for k in ("pattern_or_sheen", "shade_or_dark"):
            flags[k][yy, xx] = c[k][inside]
    out = {k: v[::step, ::step].astype(np.float16) for k, v in out.items()}
    if masks:
        out.update({f"mask_{k}": v[::step, ::step] for k, v in flags.items()})
    return out


def crop_box(canopy, leaf_boxes, wh, margin):
    """Canopy box + margin x its long side; without a canopy box: union of the leaf boxes (only the dry-run variants pass leaf boxes)."""
    if canopy is None and not leaf_boxes:
        return None, "none"
    b = canopy or [min(l[0] for l in leaf_boxes), min(l[1] for l in leaf_boxes), max(l[2] for l in leaf_boxes), max(l[3] for l in leaf_boxes)]
    pad = margin * max(b[2] - b[0], b[3] - b[1])
    return [max(0, int(b[0] - pad)), max(0, int(b[1] - pad)), min(wh[0], int(np.ceil(b[2] + pad))), min(wh[1], int(np.ceil(b[3] + pad)))], \
        "canopy_box" if canopy else "leaf_box_union"


def k2_predict(model, rgb, crop):
    """K2 as trained: crop, long side down to 2048 (INTER_AREA), imgsz 1280, conf 0.05. -> [(box xyxy, conf, kpts 4x3)] photo px."""
    x0, y0, x1, y1 = crop
    img = np.ascontiguousarray(rgb[y0:y1, x0:x1, ::-1])       # ultralytics takes BGR arrays
    s = min(1.0, K2["max_side"] / max(img.shape[:2]))
    if s < 1:
        img = cv2.resize(img, (round(img.shape[1] * s), round(img.shape[0] * s)), interpolation=cv2.INTER_AREA)
    r = model.predict(img, imgsz=K2["imgsz"], conf=K2["conf"], iou=K2["iou"], max_det=K2["max_det"], verbose=False)[0]
    if r.keypoints is None or r.keypoints.conf is None or not len(r.boxes):
        return []
    xy, kc = r.keypoints.xy.cpu().numpy(), r.keypoints.conf.cpu().numpy()
    bx, bc = r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy()
    off = np.array([x0, y0])
    return [((bx[i].reshape(2, 2) / s + off).ravel(), float(bc[i]),
             [(None if not xy[i, k].any() else xy[i, k] / s + off, float(kc[i, k])) for k in range(4)]) for i in range(len(bx))]


# ---------------------------------------------------------------------------------------------------------- one photo
def extract(path, models: Models, tier: str = "core", not_alocasia: bool = False, external_plant_id=None, placeholder=None):
    """-> (record, Store, ctx). ctx keeps the masks / pixels so the dry run can measure variants without re-running models."""
    from PIL import Image
    from phone_analysis import correct, ingest, leaf_deviation as ld, masks as pmasks, organ_graph, preprocess
    from phone_analysis.providers import depth as depth_api
    from providers import organ
    ph = {**PLACEHOLDER, **(placeholder or {})}
    path, clock, store = Path(path), Clock(), Store()
    raw = path.read_bytes()
    with clock("read"):
        info = ingest.read_meta(path)
        image, profile = preprocess.to_srgb(Image.open(path))
        rgb = np.ascontiguousarray(np.asarray(image))
    H, W = rgb.shape[:2]
    wh = (W, H)
    exif = info["exif"]
    capture = next((exif[k] for k in sorted(exif) if "time" in k and "exposure" not in k and isinstance(exif[k], str)), None)
    cam_src = ["EXIF"]
    camera = {"original_size_after_orientation": [W, H], "format": info["format"], "exif_orientation": info["exif_orientation"],
              "source_profile": profile["source_profile"], "profile_converted": profile["profile_converted"], "profile_flags": profile["flags"]}
    camera.update({k: (v if v is not None else wrapped_null("not_in_file", cam_src)) for k, v in exif.items()})
    camera.update({k: wrapped_null("no_calibration") for k in ("intrinsics", "rotation", "lens_correction", "camera_pose", "reference_object_size")})
    switches = {k: os.environ.get(k, d) for k, d in (("FARM_RAW_EXTRACT", "off"), ("FARM_RAW_EXTRACT_TIER", "core"), ("FARM_ENGINE", ""),
                                                     ("FARM_LEAF_MASK", ""), ("FARM_ORGAN", ""), ("FARM_LEAF_DUP_RULE", "off"),
                                                     ("FARM_MASK_REFINE", "inbox" if os.environ.get("KAGGLE_KERNEL_RUN_TYPE") else "off"))}
    # owner 2026-12-08: in-box refinement + CRF for the individual-plant leaf masks, on by default only on Kaggle for now
    # (SimpleCRF builds there; not on this PC). Elsewhere default off; an explicit FARM_MASK_REFINE wins. App and model1: off.
    switches["mask_refine"] = "off" if switches["FARM_MASK_REFINE"].strip().lower() == "off" else "inbox"
    switches["mask_refine_setting"] = (MODEL2_REFINE["label"] + " (owner decision 2026-12-08)" if switches["mask_refine"] == "inbox"
                                       else "off: existing SAM box masks")
    switches.update({f"owner.{k}": f"{v} (owner decision 2026-12-06)" if v == PLACEHOLDER[k] else f"{v} (variant run, not the owner's value)"
                     for k, v in ph.items() if k in OWNER_CHOSEN})
    switches.update({f"placeholder.{k}": f"{v} (dry-run placeholder, not chosen by owner)" for k, v in ph.items() if k not in OWNER_CHOSEN})
    switches["not_alocasia_flag"] = str(bool(not_alocasia)).lower()
    record = {"schema_version": "0.2", "tier": tier, "status": "not_alocasia" if not_alocasia else "ok",
              "photo": {"photo_id": path.stem, "external_plant_id": external_plant_id, "sha256": info["sha256"], "width_px": W, "height_px": H,
                        "capture_time": capture,
                        "crop_scope": "caller flag only (owner O3): the photo itself is not tested for being an Alocasia"},
              "camera": camera}
    ld_params = ld.load_params()
    corr_cfg = correct.block(models.config)

    def provenance():
        return {"code_version": code_version(),
                "params_sha256": sha(json.dumps({"leaf_deviation": ld.params_sha256(ld_params), "correction": correct.params_sha256(corr_cfg),
                                                 "depth": models.organs["depth"], "k2": K2, "placeholder": ph, "organ_offset": organ.offset_sha()},
                                                sort_keys=True, default=str).encode()),
                "model_files": models.files(), "remote_calls": remote, "switches": switches,
                "runtime_s": {k: round(v, 3) for k, v in clock.items()}, "timestamp": datetime.now().astimezone().isoformat(timespec="seconds")}

    remote = []
    if not_alocasia:
        record["provenance"] = provenance()
        return record, store, {}

    # ---- boxes (existing detectors) ----
    with clock("boxes"):
        found, _ = models.det.detect(image)
    canopies = sorted((b for b in found if b["cls"] == "canopy"), key=lambda b: -b["conf"])
    pots = [b for b in found if b["cls"] == "pot"]
    leaves = sorted((b for b in found if b["cls"] not in models.pa.NOT_A_LEAF), key=lambda b: (b["x1"], b["y1"]))
    canopy = [canopies[0][k] for k in ("x1", "y1", "x2", "y2")] if canopies else None
    names = {m.name == models.pa.CANOPY_MODEL: f"{m.name} {m.version}" for m in models.det.models}
    record["plant"] = {"canopy_box": box(canopies[0], wh, names[True]) if canopies else {"unresolved_reason": "no_canopy_box"},
                       "pot_box": box(pots[0], wh, names[True]) if pots else {"unresolved_reason": "no_pot_box", "detail": "no pot detector in this pipeline"},
                       "canopy_pot_association": wrapped_null("no_pot_box"), "pot_width_px": wrapped_null("no_pot_box")}
    if len(canopies) > 1:
        record["plant"]["canopy_box"]["other_canopy_boxes"] = [box(b, wh, names[True]) for b in canopies[1:]]

    # ---- photometric correction (existing correct.py); the colour block itself is measured on uncorrected pixels, as the app does ----
    with clock("correction"):
        corr, cmeta = correct.correct_array(rgb, corr_cfg, boxes=[[b[k] for k in ("x1", "y1", "x2", "y2")] for b in canopies] or None)
    record["correction"] = {"applied": False, "params_sha256": correct.params_sha256(corr_cfg),
                            "note": "applied=false: leaf_deviation is measured on uncorrected sRGB (existing app path); "
                                    "the gains below produce the *_photometric_corrected_* percentiles only"}
    for k, v in cmeta.items():
        for kk, vv in (v.items() if isinstance(v, dict) else [(None, v)]):
            record["correction"][k if kk is None else f"{k}.{kk}"] = M.r(vv, 6) if isinstance(vv, (float, list, tuple, np.ndarray)) and not isinstance(vv, str) \
                and all(isinstance(x, (int, float)) for x in np.ravel(vv)) else vv

    # ---- depth (one inference per photo; statistics are core) ----
    with clock("depth"):
        native, dinfo = models.depth.infer(rgb)
    q = np.percentile(native, [25, 50, 75])
    pstats = {"min": float(native.min()), "max": float(native.max()), "median": float(q[1]), "iqr": float(q[2] - q[0])}
    depth_photo = {"_meta": meta("proposal", [DEPTH_SRC], coordinate_system="depth_native",
                                 limits=["relative inverse depth, larger = nearer; scale and shift are arbitrary per photo"]),
                   "native_hw": dinfo["native_hw"], "model_input_hw": dinfo["model_input_hw"], **{k: M.r(v, 4) for k, v in pstats.items()}}

    # ---- leaf masks (existing SAM path + existing overlap rule) ----
    if switches["mask_refine"] == "inbox" and leaves:
        with clock("sam"):
            found_masks = refined_masks(models.sam.predictor, rgb, leaves)
    else:
        with clock("sam"):
            found_masks = models.sam.masks(rgb, [(b["x1"], b["y1"], b["x2"], b["y2"]) for b in leaves]) if leaves else []
    with clock("overlap_rule"):
        mask_list, moved = ld.resolve_overlaps([m for m, _ in found_masks], [b["conf"] for b in leaves]) if leaves else ([], [])
    stage, stage_why = models.pa._stage_detector()
    staged = None
    if stage is not None:                                        # owner O18: only with the key in the environment
        try:
            with clock("roboflow_stage"):
                staged, _ = models.pa.StageJoinDetector(models.det, stage, "").detect(image)
            staged = sorted((b for b in staged if b["cls"] not in models.pa.NOT_A_LEAF), key=lambda b: (b["x1"], b["y1"]))
            remote.append({"service": "roboflow workflow (stage)", "model_version": None, "called_at": datetime.now().astimezone().isoformat(timespec="seconds")})
        except Exception as e:                                   # network, quota ...: reported, extraction continues
            staged, stage_why = None, f"{type(e).__name__}"

    near = np.zeros((H, W), bool)
    near[:EDGE_TOUCH_PX] = near[-EDGE_TOUCH_PX:] = True
    near[:, :EDGE_TOUCH_PX] = near[:, -EDGE_TOUCH_PX:] = True
    min_sol = ld_params["mask_min_solidity"]["value"]
    mask_cfg = models.config["thresholds"]["leaf_colour"]["mask"]
    out_leaves, lctx, offset_in = [], [], []
    for i, b in enumerate(leaves):
        lid = f"L{i + 1:02d}"
        leaf = {"leaf_local_id": lid, "persistent_leaf_id": None, "box": box(b, wh, names[False]), "counted": True}
        if staged is not None and i < len(staged) and staged[i].get("stage_source") == "roboflow":
            leaf["stage_proposal"] = {"_meta": meta("proposal", ["roboflow workflow (remote, not reproducible over time)"]),
                                      "stage": staged[i]["cls"], "join_iou": M.r(staged[i].get("stage_iou"), 4)}
        else:
            leaf["stage_proposal"] = unres("model_unavailable", ["roboflow workflow"], limits=[str(stage_why or "no stage box joined to this leaf")])
        m = mask_list[i]
        c = {"id": lid, "mask": None, "colour": None, "box": [b[k] for k in ("x1", "y1", "x2", "y2")]}
        lctx.append(c)
        if m is None or not m.any():
            leaf["mask"] = {"unresolved_reason": "no_leaf_mask", "detail": "SAM mask empty after the overlap rule"}
            offset_in.append((i + 1, None, "no_leaf_mask"))
            out_leaves.append(leaf)
            continue
        with clock("leaf_geometry"):
            ys, xs = np.nonzero(m)
            op, cl = pmasks.kernel_sizes(len(xs), mask_cfg)
            pad = max(cl, 2) + 2
            oy, ox = max(0, ys.min() - pad), max(0, xs.min() - pad)
            mc = np.zeros((ys.max() + pad + 1 - oy, xs.max() + pad + 1 - ox), bool)       # padded past the photo edge too: cleaning needs the margin
            mc[ys - oy, xs - ox] = True
            nc = np.zeros_like(mc)
            hh, ww = min(mc.shape[0], H - oy), min(mc.shape[1], W - ox)
            nc[:hh, :ww] = near[oy:oy + hh, ox:ox + ww]
            off = np.array([ox, oy], np.float64)
            solidity = ld.mask_solidity(m)
            withheld = "border_mask" if (m & near).any() else "mask_low_convexity" if solidity < min_sol else None
            rule = {"border_mask": f"mask within {EDGE_TOUCH_PX} px of the photo border -> not measured by the app (still counted)",
                    "mask_low_convexity": f"mask solidity < {min_sol} -> not measured by the app (still counted)"}.get(withheld)
            src = [SAM_SRC, names[False]]
            leaf["mask"] = store.packed("masks.npz", lid, mc, src, coordinate_system="photo_px", crop_offset_xy=[int(ox), int(oy)])
            morph = M.morphology(mc, c["box"], pmasks.shape(mc))
            morph["centroid_xy"] = M.r(np.array(morph["centroid_xy"]) + off, 1)
            leaf["morphology"] = {"_meta": meta("derived", src + ["phone_analysis.masks.shape", "raw_extract.measures"], units={"*_px": "photo pixels"},
                                                coordinate_system="photo_px",
                                                limits=["projected 2D shape of the visible mask; not leaf area or length in cm", "pot-normalised values: no pot box"]),
                                  **morph, "pot_normalised": unres("no_pot_box")}
            leaf["mask_quality"] = {"_meta": meta("derived", src, existing_rule=rule, values_withheld_reason=None,
                                                  limits=["cleanup_change_share is diagnostic: the cleaned mask is not used anywhere"]),
                                    "sam_score": M.r(found_masks[i][1], 4), "solidity": M.r(solidity, 4), "convexity": morph["convexity"],
                                    "overlap_px_moved": int(moved[i]), **M.mask_quality(mc, pmasks.clean(mc, op, cl), nc),
                                    "app_would_withhold": withheld}
            _, tipinfo = ld.tip_axis(mc, float(ld_params["tip_end_share"]))
            tip, base = np.array(tipinfo["tip_xy"]) + off, np.array(tipinfo["base_xy"]) + off
            cs, ca = M.contour_block(mc, tip - off, base - off, ph["contour_n"], ph["curvature_smooth_frac"])
            full = ca["contour_full_xy"] + off.astype(np.int32)
            leaf["contour"] = {"_meta": meta("derived", src + ["raw_extract.measures"], coordinate_system="photo_px",
                                             limits=["start point = contour point nearest the derived tip; clockwise on screen",
                                                     "normalised: centroid at 0, +x = base -> tip, scale = sqrt(mask area)"]),
                               **cs, "arrays": {
                                   "resampled_xy": store.ref("contours.npz", f"{lid}_resampled_xy", ca["contour_resampled_xy"] + off.astype(np.float32), src, coordinate_system="photo_px"),
                                   "normalised": store.ref("contours.npz", f"{lid}_normalised", ca["contour_normalised"], src, coordinate_system="leaf_normalised"),
                                   "full_xy": store.ref("contours.npz", f"{lid}_full_xy", full, src, coordinate_system="photo_px")}}
            pts, sinus = M.leaf_points(mc, tip - off, base - off, ph["lobe_axis_share"])
            ksrc = ["leaf_deviation.tip_axis (narrower end of the mask axis)", SAM_SRC]
            gsrc = ["raw_extract.measures (mask geometry)", SAM_SRC]
            kp = {"tip": point(tip, wh, ksrc), "base": point(base, wh, ksrc),
                  "midrib_candidate": point(None, wh, [], reason="not_requested")}
            kp.update({k: point(None if v is None else v + off, wh, gsrc, reason="occluded" if k.startswith("lobe") else None) for k, v in pts.items()})
            leaf["keypoints"] = kp
            leaf["morphology"]["basal_sinus_depth_px"] = M.r(sinus, 1)
            c.update(mask=m, mc=mc, off=(int(oy), int(ox)), tip=tip, base=base, contour=full, centroid=np.array(morph["centroid_xy"]),
                     area=len(xs), axial=morph["principal_axis_axial_deg"], withheld=withheld)
        with clock("leaf_skeleton"):
            ss, sa = M.skeleton_block(mc, (int(ox), int(oy)), organ_graph)
            leaf["skeleton"] = {"_meta": meta("geometric_skeleton", ["phone_analysis.organ_graph (Zhang thinning, skan)", SAM_SRC],
                                              limits=["medial axis of the mask shape: not a midrib, not veins; the existing prune step is not applied"]), **ss}
            if tier == "extended":
                leaf["skeleton"]["arrays"] = {k: store.ref("skeletons.npz", f"{lid}_{k}", a, [SAM_SRC], "extended", coordinate_system="photo_px") for k, a in sa.items()}
        with clock("leaf_colour"):
            groups, c["colour"] = colour_blocks(rgb, corr, m, ld_params, tip, base, ph["grid"], "phone_analysis.correct " + str(cmeta.get("estimator", "")))
            for g in groups.values():
                if withheld and g["_meta"]["measurement_type"] != "unresolved":            # owner O14: values exported, marked
                    g["_meta"].update(values_withheld_reason=withheld, existing_rule=rule)
            leaf.update(groups)
        with clock("leaf_depth"):
            tn = None
            if tier == "extended":
                tn, _ = M.ts(xs, ys, M.frame(tip, base))
                tn = np.clip(tn, 0, 1)
            leaf["depth"] = depth_block(native, xs, ys, wh, pstats, {"tip": tip, "base": base, "centroid": c["centroid"]}, tier, tn)
        desc = {"_meta": meta("derived", [SAM_SRC, "raw_extract.measures"], limits=["descriptors for a later matcher; no leaf identity is claimed"]),
                "centroid_norm": M.r(c["centroid"] / wh, 5), "area_share_of_photo": M.r(len(xs) / (W * H), 6),
                "tip_axis_direction_deg": M.r(np.degrees(np.arctan2(*(tip - base)[::-1])) % 360, 2)}
        if tier == "extended":
            leaf["texture"] = texture_block(rgb, mc[:hh, :ww], (int(oy), int(ox)), models.config["thresholds"]["leaf_colour"]["texture"], clock)
            if models.dino:
                with clock("dinov2"):
                    x0, y0, x1, y1 = (int(v) for v in (max(0, b["x1"]), max(0, b["y1"]), np.ceil(b["x2"]), np.ceil(b["y2"])))
                    desc["embedding"] = store.ref("embeddings.npz", lid, embed(models.dino, rgb[y0:y1, x0:x1]), [DINO["id"] + " CLS, leaf box crop"], "extended",
                                                  normalisation="none; processor default resize 256 + centre crop 224 (box edges may be cut)")
        leaf["temporal_descriptors"] = desc
        offset_in.append((i + 1, None, withheld) if withheld else (i + 1, m, ""))       # the app gives leaf_offset only the masks it measures
        out_leaves.append(leaf)
    record["leaves"] = out_leaves
    have = [c for c in lctx if c["mask"] is not None]

    # ---- petioles: K2 on the canopy crop (as trained). No canopy box -> unresolved; other crops are measured in the dry run only ----
    petioles, pctx = [], []
    k2_src = ["K2 yolo11-pose (unregistered), canopy crop"]
    crop, crop_kind = crop_box(canopy, [], wh, 0.0)
    if crop is not None:
        with clock("k2"):
            dets = k2_predict(models.k2, rgb, crop)
        dets.sort(key=lambda d: (d[0][0], d[0][1]))
        for j, (bx, bc, kps) in enumerate(dets):
            pid = f"P{j + 1:02d}"
            named = dict(zip(K2["names"], kps))
            P = {k: point(named[k][0], wh, k2_src, "proposal", "detected", named[k][1]) for k in ("base", "junction", "tip")}
            P["mid_model"] = point(named["mid"][0], wh, k2_src, "proposal", "detected", named["mid"][1])
            both = named["base"][0] is not None and named["junction"][0] is not None
            P["mid_derived"] = point((named["base"][0] + named["junction"][0]) / 2 if both else None, wh, ["midpoint of K2 base and junction"], derived=True)
            pet = {"petiole_local_id": pid, "box": {"xyxy": M.r(bx, 1), "xyxy_norm": M.r(bx / [W, H, W, H], 5), "score": M.r(bc, 4), "source": k2_src, "is_proposal": True},
                   "points": P}
            geo = {"_meta": meta("proposal", k2_src, coordinate_system="photo_px", limits=["straight chord between two model points, projected 2D; not petiole length"])}
            if both:
                d = named["junction"][0] - named["base"][0]
                geo.update(chord_base_to_junction_px=M.r(np.hypot(*d), 1), direction_base_to_junction_deg=M.r(np.degrees(np.arctan2(d[1], d[0])) % 360, 2))
                line = named["base"][0] + np.linspace(0, 1, 11)[:, None] * d
                dv = depth_api.bilinear(native, depth_api.photo_to_native(line, wh, native.shape))
                pet["depth_along_path"] = {"_meta": meta("proposal", [DEPTH_SRC] + k2_src, coordinate_system="depth_native",
                                                         limits=["11 samples on the straight chord base -> junction; the chord may leave the petiole"]),
                                           "rel_depth": M.r(dv, 4), "junction_minus_base": M.r(dv[-1] - dv[0], 4)}
            pet["geometry"] = geo
            cands = []
            j_xy, t_xy = named["junction"][0], named["tip"][0]
            for c in have if j_xy is not None else []:
                poly = c["contour"].reshape(-1, 1, 2).astype(np.float32)
                dj = cv2.pointPolygonTest(poly, (float(j_xy[0]), float(j_xy[1])), True)
                comp = {"junction_to_mask_px": M.r(max(0.0, -dj), 1), "junction_inside_mask": bool(dj >= 0),
                        "junction_inside_box": bool(c["box"][0] <= j_xy[0] <= c["box"][2] and c["box"][1] <= j_xy[1] <= c["box"][3]),
                        "junction_to_centroid_px": M.r(np.hypot(*(c["centroid"] - j_xy)), 1)}
                if t_xy is not None:
                    a, bb = t_xy - j_xy, c["centroid"] - j_xy
                    comp["k2_tip_inside_mask"] = bool(cv2.pointPolygonTest(poly, (float(t_xy[0]), float(t_xy[1])), False) >= 0)
                    comp["direction_cosine_junction_tip_vs_centroid"] = M.r(a @ bb / max(np.hypot(*a) * np.hypot(*bb), 1e-9), 4)
                cands.append({"leaf_local_id": c["id"], "association_score": None, "components": comp})
            pet["leaf_association"] = {"status": "unresolved", "chosen_leaf_local_id": None, "candidates": cands, "is_proposal": True,
                                       "unresolved_reason": None if cands else "no_leaf_mask",
                                       "note": "no association is chosen and no score formula is fixed (owner: candidates only)"}
            petioles.append(pet)
            pctx.append({"id": pid, **{k: named[k][0] for k in K2["names"]}})
    record["petioles"] = petioles
    att_reason = None if petioles else ("no_canopy_box" if crop is None else "no_petiole_found")
    for leaf in out_leaves:
        if "keypoints" in leaf:
            leaf["keypoints"]["petiole_attachment"] = point(None, wh, ["K2 junction candidates: see petioles[].leaf_association"], reason=att_reason)

    # ---- plant geometry ----
    with clock("plant_geometry"):
        geom = {}
        off_rec = organ.leaf_offset(offset_in, canopy)                                    # existing leaf_offset_v1, untouched
        code = {"no_canopy_box": "no_canopy_box", "no_usable_mask": "no_leaf_mask"}.get(off_rec.get("reason_code"))
        geom["leaf_offset"] = {"_meta": meta("unresolved" if off_rec.get("status") == "unresolved" else "inferred_relation",
                                             ["providers/organ.py::leaf_offset (leaf_offset_v1)", SAM_SRC], unresolved_reason=code,
                                             limits=["image-plane quantity; changes with the camera angle; not a lean angle of the plant"]), **off_rec}
        lean = organ.pipeline_lean(raw, canopy)                                           # existing; owner petiole lines only
        rec = lean.get("pipeline_lean")
        lsrc = ["providers/organ.py::pipeline_lean (owner petiole lines)"]
        if rec is None:
            geom["pipeline_lean"] = unres("no_owner_lines" if "소유자 잎자루 선 없음" in lean.get("pipeline_lean_reason", "") else "model_unavailable",
                                          lsrc, limits=[lean.get("pipeline_lean_reason", "")])
        else:
            geom["pipeline_lean"] = {"_meta": meta("unresolved" if rec.get("status") == "unresolved" else "inferred_relation", lsrc, False,
                                                   unresolved_reason="no_owner_lines" if rec.get("status") == "unresolved" else None),
                                     **{k: v for k, v in rec.items() if k != "seconds"}}   # seconds is a timing: kept out for byte-identical records
        geom["depth_photo"] = depth_photo
        gsrc = [SAM_SRC, "raw_extract.measures"]
        gm = lambda **kw: meta("derived", gsrc, coordinate_system="photo_px", **kw)
        geom["counts"] = {"_meta": meta("derived", [names[False], SAM_SRC]), "leaf_count_detected": len(leaves), "leaf_count_with_mask": len(have),
                          "leaf_count_border_touching": sum(c.get("withheld") == "border_mask" for c in have), "petiole_candidates_detected": len(petioles),
                          "canopy_boxes_detected": len(canopies)}
        if have:
            union = np.zeros((H, W), bool)
            for c in have:
                union |= c["mask"]
            uy, ux = np.nonzero(union)
            hull = cv2.convexHull(np.stack([ux, uy], 1).astype(np.int32))
            (_, _), (rw, rh), ang = cv2.minAreaRect(hull)
            cen = np.array([ux.mean(), uy.mean()])
            scale = np.sqrt(len(ux))
            cents, areas = np.array([c["centroid"] for c in have]), np.array([c["area"] for c in have], np.float64)
            rel = cents - cen
            geom["canopy"] = {"_meta": gm(limits=["canopy = union of the visible leaf masks, not the canopy box"]),
                              "area_px": int(len(ux)), "width_px": int(ux.max() - ux.min() + 1), "height_px": int(uy.max() - uy.min() + 1),
                              "hull_area_px": M.r(cv2.contourArea(hull), 1), "centroid_xy": M.r(cen, 1),
                              "orientation_axial_deg": M.r((ang if rw >= rh else ang + 90) % 180, 2),
                              "occupancy_of_canopy_box": M.r(len(ux) / ((canopy[2] - canopy[0]) * (canopy[3] - canopy[1])), 4) if canopy else None,
                              "occupancy_of_hull": M.r(len(ux) / max(cv2.contourArea(hull), 1e-9), 4)}
            ang_r = np.degrees(np.arctan2(rel[:, 1], rel[:, 0])) % 360
            ids = [c["id"] for c in have]
            geom["radial_leaf_distribution"] = {"_meta": gm(limits=["about the centroid of the mask union; radius / sqrt(union area)"]), "leaf_local_id": ids,
                                                "angle_deg": M.r(ang_r, 2), "radius_over_sqrt_canopy_area": M.r(np.hypot(rel[:, 0], rel[:, 1]) / scale, 4),
                                                "circular": M.circ(ang_r, 360)}
            axial = [c["axial"] for c in have]
            direc = [float(np.degrees(np.arctan2(*(c["tip"] - c["base"])[::-1])) % 360) for c in have]
            geom["leaf_orientation"] = {"_meta": gm(), "leaf_local_id": ids, "principal_axis_axial_deg": axial, "circular_axial": M.circ(axial, 180)}
            geom["leaf_direction"] = {"_meta": gm(limits=["base -> tip of the mask axis; the tip is the narrower end, not anatomy"]), "leaf_local_id": ids,
                                      "base_to_tip_deg": M.r(direc, 2), "circular": M.circ(direc, 360)}
            if len(have) > 1:
                dd = np.hypot(cents[:, None, 0] - cents[None, :, 0], cents[:, None, 1] - cents[None, :, 1])
                np.fill_diagonal(dd, np.inf)
                geom["leaf_spacing"] = {"_meta": gm(), "leaf_local_id": ids, "nearest_centroid_px": M.r(dd.min(1), 1),
                                        "nearest_centroid_over_sqrt_canopy_area": M.r(dd.min(1) / scale, 4)}
            pairs = []
            for a in range(len(lctx)):
                for bb in range(a + 1, len(lctx)):
                    A, B = lctx[a]["box"], lctx[bb]["box"]
                    iw, ih = min(A[2], B[2]) - max(A[0], B[0]), min(A[3], B[3]) - max(A[1], B[1])
                    if iw > 0 and ih > 0:
                        inter = iw * ih
                        pairs.append({"a": lctx[a]["id"], "b": lctx[bb]["id"],
                                      "box_iou": M.r(inter / ((A[2] - A[0]) * (A[3] - A[1]) + (B[2] - B[0]) * (B[3] - B[1]) - inter), 4)})
            geom["overlap_candidates"] = {"_meta": gm(limits=["box overlap only: which leaf is in front is not decided"]), "pairs": pairs,
                                          "overlap_px_moved": {c["id"]: int(moved[k]) for k, c in enumerate(lctx)}}
            geom["leaf_area_distribution"] = {"_meta": gm(), "leaf_local_id": ids, "area_px": areas.astype(int).tolist(),
                                              "area_share_of_canopy": M.r(areas / len(ux), 4), "percentile_levels": list(M.P9), "area_px_percentiles": M.pcts(areas, 1)}
        chords = [p["geometry"] for p in petioles if "chord_base_to_junction_px" in p["geometry"]]
        if chords:
            dirs = [g["direction_base_to_junction_deg"] for g in chords]
            geom["petiole_distribution"] = {"_meta": meta("proposal", k2_src, coordinate_system="photo_px"),
                                            "chord_px_percentiles": M.pcts([g["chord_base_to_junction_px"] for g in chords], 1),
                                            "percentile_levels": list(M.P9), "direction_circular": M.circ(dirs, 360)}
        record["plant_geometry"] = geom

    # ---- structural graph (candidates only) ----
    nodes, edges = [], []
    node = lambda nid, typ, xy, src: nodes.append({"id": nid, "type": typ, "xy": M.r(xy, 1), "visibility": 0 if xy is None else 1, "source": src})
    if off_rec.get("base_xy"):
        node("plant_base", "plant_base", off_rec["base_xy"], ["leaf_offset_v1 base point: " + str(off_rec.get("base_status"))])
    for c in have:
        node(f"{c['id']}:instance", "leaf_instance", c["centroid"], [SAM_SRC])
        node(f"{c['id']}:tip", "leaf_tip", c["tip"], ["leaf_deviation.tip_axis"])
    for p, pet in zip(pctx, petioles):
        node(f"{p['id']}:base", "petiole_base", p["base"], k2_src)
        node(f"{p['id']}:junction", "leaf_petiole_attachment", p["junction"], k2_src)
        g = pet["geometry"]
        edges.append({"id": f"{p['id']}:petiole", "a": f"{p['id']}:base", "b": f"{p['id']}:junction", "organ_type": "petiole",
                      "length_px": g.get("chord_base_to_junction_px"), "orientation_deg": g.get("direction_base_to_junction_deg"),
                      "path_xy": [M.r(p[k], 1) for k in ("base", "mid", "junction") if p[k] is not None],
                      "association_score": None, "visibility": 1 if "chord_base_to_junction_px" in g else 0, "source": k2_src, "candidates": []})
        edges.append({"id": f"{p['id']}:leaf", "a": f"{p['id']}:junction", "b": None, "organ_type": "leaf_petiole_association", "length_px": None,
                      "orientation_deg": None, "path_xy": [], "association_score": None, "visibility": 0, "source": k2_src + [SAM_SRC],
                      "candidates": pet["leaf_association"]["candidates"]})
    graph = {"schema_version": "0.2", "photo_id": path.stem, "coordinate_system": "photo_px", "is_proposal": True, "nodes": nodes, "edges": edges,
             "limits": ["no stem and no parent-child edge: nothing in this pipeline observes them",
                        "leaf_petiole_association edges have b = null: candidates only, none chosen"]}
    gbytes = json.dumps(graph, ensure_ascii=False, indent=1).encode("utf-8")
    record["structural_graph_file"] = {"file": "structural_graph.json", "key": "", "shape": [len(nodes), len(edges)], "dtype": "json",
                                       "sha256": sha(gbytes), "source": k2_src + [SAM_SRC], "is_proposal": True, "tier": "core"}

    # ---- extended arrays ----
    arrays = {}
    if tier == "extended":
        arrays["depth_native"] = store.ref("depth.npz", "rel_depth_native", native.astype(np.float16), [DEPTH_SRC], "extended", coordinate_system="depth_native",
                                           scale_to_photo=[W / native.shape[1], H / native.shape[0]], units="relative inverse depth, larger = nearer",
                                           normalisation="none; photo min / max / median / IQR in plant_geometry.depth_photo", validity_mask_key=None)
        with clock("g4_petiole_lines"):
            import torch
            k = G4_LONG_SIDE / max(W, H)
            gw, gh = max(32, round(W * k / 32) * 32), max(32, round(H * k / 32) * 32)     # the size predict_whole works at
            small = cv2.resize(rgb, (gw, gh), interpolation=cv2.INTER_AREA)
            prob = models.g4_code.predict_whole(models.g4, small, (0, 0, gw, gh), max(gw, gh), torch.device("cpu"))
            arrays["petiole_line_prob"] = store.ref("petiole_lines.npz", "prob_native", prob.astype(np.float16), [G4_SRC], "extended",
                                                    coordinate_system="g4_native", scale_to_photo=[W / gw, H / gh], units="sigmoid probability 0-1",
                                                    normalisation="none; no cut-off applied, no lines traced (the cut-off is the owner's choice)",
                                                    validity_mask_key=None)
        with clock("depth_flip"):
            flipped, _ = models.depth.infer(np.ascontiguousarray(rgb[:, ::-1]))
            depth_photo["flip_agreement_pearson_r"] = M.r(np.corrcoef(native.ravel(), flipped[:, ::-1].ravel())[0, 1], 5)
        with clock("colour_maps"):
            cm_crop, cm_kind = crop_box(canopy, [], wh, ph["crop_margin"])  # owner O9: no canopy box -> no colour maps
            if cm_crop is not None:
                for k, a in colour_maps([c["colour"] for c in lctx], cm_crop).items():
                    kw = dict(coordinate_system="photo_px", crop_offset_xy=cm_crop[:2], scale_to_photo=[1.0, 1.0], validity_mask_key="mask_valid",
                              normalisation=f"crop = {cm_kind} + {ph['crop_margin']} margin; NaN outside measured leaf pixels")
                    arrays[f"colour_{k}"] = (store.packed if a.dtype == bool else store.ref)("color_maps.npz", k, a, ["leaf_deviation v2.1", SAM_SRC], "extended", **kw)
    record["arrays"] = arrays
    r_ = lambda rule, value, effect, where: {"rule": rule, "value": value, "effect": effect, "defined_in": where}
    record["existing_rules_in_effect"] = [
        r_("box confidence", models.pa.CONFIDENCE / 100.0, "boxes below it are not returned by the detectors", "alocasia-farm/providers/__init__.py CONFIDENCE"),
        r_("leaf duplicate box rule (C45)", "on" if models.pa.DUP_RULE_ON else "off", "drops the weaker of two boxes on one leaf when on", "providers/phone_analysis.py"),
        r_("mask overlap", "higher box confidence keeps the pixels", "overlap pixels are removed from the other leaf mask", "phone_analysis/leaf_deviation.py::resolve_overlaps"),
        r_("photo border", EDGE_TOUCH_PX, "app: leaf not measured (still counted); here: values exported with values_withheld_reason border_mask", "alocasia-farm/homefarm_ext.py EDGE_TOUCH_PX"),
        r_("mask_min_solidity", min_sol, "app: leaf not measured (still counted); here: values exported with values_withheld_reason mask_low_convexity", "config/plant_state.json"),
        r_("minimum measured pixels", 50, "below it the colour groups of a leaf are unresolved", "phone_analysis/leaf_deviation.py::measure"),
        r_("pixel rules", {k: v for k, v in ld_params["pixels"].items()}, "edge band, clipped and very dark pixels are not measured", "config/config.json thresholds.leaf_colour.pixels"),
        r_("tip_end_share", ld_params["tip_end_share"], "the narrower end of the mask axis is called tip", "config/plant_state.json"),
        r_("K2 prediction", {k: K2[k] for k in ("max_side", "imgsz", "conf", "iou", "max_det")}, "petiole candidates below conf are not returned", "runs/261203_petiole_kp/k2_kaggle_kernel.py"),
        r_("pipeline_lean plant match IoU", organ.PLANT_MATCH_IOU, "pipeline plant must overlap the canopy box by this much", "providers/organ.py"),
        r_("stage join IoU", models.pa.STAGE_JOIN_IOU, "a remote stage box is joined to a leaf box at this overlap (only when the remote model is called)", "providers/phone_analysis.py")]
    record["provenance"] = provenance()
    return record, store, {"rgb": rgb, "corr": corr, "native": native, "leaves": lctx, "canopy": canopy, "wh": wh, "clock": clock, "graph_bytes": gbytes,
                           "petioles": pctx, "ld_params": ld_params}


# ---------------------------------------------------------------------------------------------------------- checks, output
def _walk(o, path=""):
    yield path, o
    for k, v in (o.items() if isinstance(o, dict) else enumerate(o) if isinstance(o, list) else ()):
        yield from _walk(v, f"{path}/{k}")


def check(record: dict) -> list[str]:
    """Unit checks of CONTRACT.md section 7 on one record. -> the list of checks passed; raises on a failure."""
    import jsonschema
    jsonschema.Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8"))).validate(record)
    for p, o in _walk(record):
        if isinstance(o, dict) and o.get("visibility") == 0:
            assert not {"x", "y", "x_norm", "y_norm", "xy"} & set(o), f"visibility 0 with coordinates at {p}"
    text = json.dumps({k: v for k, v in record.items() if k != "existing_rules_in_effect"}, ensure_ascii=False).lower()
    hit = [w for w in FORBIDDEN if w in text]
    assert not hit, f"class words in the record: {hit}"
    done = ["schema 0.2 valid", "visibility 0 has no coordinates", "no class words (" + ", ".join(FORBIDDEN) + ")"]
    if record["status"] == "ok":
        g = record["plant_geometry"]
        lo, pl = json.dumps(g["leaf_offset"], ensure_ascii=False), json.dumps(g["pipeline_lean"], ensure_ascii=False)
        assert "pipeline_lean" not in lo.replace("pipeline_lean (", "") and "angle_from_vertical" not in lo, "leaf_offset holds pipeline_lean values"
        assert "leaf_offset" not in pl, "pipeline_lean holds leaf_offset values"
        for pet in record["petioles"]:
            assert pet["points"]["mid_derived"]["derived"] is True and pet["leaf_association"]["chosen_leaf_local_id"] is None
        done += ["leaf_offset and pipeline_lean share no values", "mid_derived flagged derived, no association chosen"]
    return done


def write(record: dict, store: Store, ctx: dict, out_dir) -> dict:
    """-> {file name: bytes on disk}."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "raw.json").write_bytes(json.dumps(record, ensure_ascii=False, indent=1).encode("utf-8"))
    if "graph_bytes" in ctx:
        (out_dir / "structural_graph.json").write_bytes(ctx["graph_bytes"])
    for name, arrs in store.files.items():
        np.savez_compressed(out_dir / name, **arrs)
    return {p.name: p.stat().st_size for p in sorted(out_dir.iterdir()) if p.is_file()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--photo", required=True)
    ap.add_argument("--out", required=True, help="folder for this photo (raw.json, npz files)")
    ap.add_argument("--tier", choices=("core", "extended"), default=os.environ.get("FARM_RAW_EXTRACT_TIER", "core"))
    ap.add_argument("--not-alocasia", action="store_true", help="caller says the photo is not an Alocasia: nothing is extracted")
    ap.add_argument("--plant-id", default=None)
    a = ap.parse_args()
    models = Models(dino=a.tier == "extended")
    record, store, ctx = extract(a.photo, models, a.tier, a.not_alocasia, a.plant_id)
    print("\n".join(check(record)))
    print(json.dumps(write(record, store, ctx, a.out), indent=1))


if __name__ == "__main__":
    main()
