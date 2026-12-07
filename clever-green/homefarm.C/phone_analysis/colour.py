"""Leaf colour from the uncorrected sRGB working image: which pixels are measured, colour statistics in
RGB / HSV / CIE L*a*b*, normalised rgb, vegetation indices, histograms, the variegation split, CIEDE2000.

Every value here comes from sRGB pixels as the phone saved them (after the profile conversion of
`preprocess`, nothing else). There is no colour correction in this flow, so camera white balance and
room light move these numbers; every row that uses them is labelled `colour_level = uncorrected`.

Conversions:
- CIE L*a*b*: sRGB (IEC 61966-2-1 transfer curve, D65 assumed) -> XYZ -> L*a*b* with the D65 white
  (0.95047, 1.0, 1.08883). Chroma C* = hypot(a*, b*), hue h = atan2(b*, a*) in degrees [0, 360).
- HSV: the usual hexcone model on the sRGB values; H in degrees [0, 360), S and V in [0, 1].
- Hue (HSV H and Lab h) is an angle: its mean, median, percentiles and std are circular (taken around
  the circular mean).
- Normalised rgb: r = R / (R + G + B), g, b (a black pixel gives 1/3 each).

Vegetation indices (computed per pixel on the sRGB values, then averaged):
- ExG   = 2g - r - b              Woebbecke, Meyer, Von Bargen and Mortensen 1995, Trans. ASAE 38(1):259-269
- ExR   = 1.4r - g                Meyer, Hindman and Laksmi 1998, Proc. SPIE 3543; used with ExG in Meyer and Neto 2008,
                                  Comput. Electron. Agric. 63:282-293
- GLI   = (2G - R - B) / (2G + R + B)   Louhaichi, Borman and Johnson 2001, Geocarto International 16(1):65-70
- VARI  = (G - R) / (G + R - B)   Gitelson, Kaufman, Stark and Rundquist 2002, Remote Sens. Environ. 80:76-87
- NGRDI = (G - R) / (G + R)       Tucker 1979, Remote Sens. Environ. 8:127-150
(r, g, b are the normalised values; R, G, B the 0-255 values. A pixel whose denominator is 0 is left out of
that index. The citations are written from memory and have not been re-checked against the papers.)
"""

import cv2
import numpy as np

WHITE_D65 = np.array([0.95047, 1.0, 1.08883])
SRGB_TO_XYZ = np.array([[0.4124564, 0.3575761, 0.1804375],
                        [0.2126729, 0.7151522, 0.0721750],
                        [0.0193339, 0.1191920, 0.9503041]])
CHANNELS = ("L", "a", "b", "C", "h")  # the Lab channels compared across leaves and dates
FULL = ("mean", "std", "med", "p10", "p90")
FULL_CHANNELS = ("R", "G", "B", "hsv_h", "hsv_s", "hsv_v", "L", "a", "b", "C", "h")
SHORT_CHANNELS = ("r_norm", "g_norm", "b_norm", "exg", "exr", "gli", "vari", "ngrdi")  # mean and std only
STAT_KEYS = [f"{c}_{s}" for c in FULL_CHANNELS for s in FULL] + [f"{c}_{s}" for c in SHORT_CHANNELS for s in ("mean", "std")]
CIRCULAR = ("hsv_h", "h")


def srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """uint8 sRGB (..., 3) -> float L*a*b* (..., 3)."""
    c = np.asarray(rgb, np.float64) / 255.0
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = linear @ SRGB_TO_XYZ.T / WHITE_D65
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def chroma_hue(lab: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return np.hypot(lab[..., 1], lab[..., 2]), np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360


def srgb_to_hsv(rgb: np.ndarray) -> np.ndarray:
    """uint8 sRGB (N, 3) -> float (N, 3): H in degrees [0, 360), S and V in [0, 1]."""
    c = np.asarray(rgb, np.float64) / 255.0
    high, low = c.max(axis=-1), c.min(axis=-1)
    delta = high - low
    safe = np.where(delta > 0, delta, 1.0)
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    hue = np.where(high == r, ((g - b) / safe) % 6, np.where(high == g, (b - r) / safe + 2, (r - g) / safe + 4))
    hue = np.where(delta > 0, hue * 60.0, 0.0) % 360
    return np.stack([hue, np.where(high > 0, delta / np.where(high > 0, high, 1.0), 0.0), high], axis=-1)


def normalised_rgb(rgb: np.ndarray) -> np.ndarray:
    """uint8 sRGB (N, 3) -> r, g, b with r + g + b = 1 (a black pixel: 1/3 each)."""
    c = np.asarray(rgb, np.float64)
    total = c.sum(axis=-1, keepdims=True)
    return np.where(total > 0, c / np.where(total > 0, total, 1.0), 1.0 / 3.0)


def vegetation_indices(rgb: np.ndarray) -> dict:
    """Per-pixel index values of uint8 sRGB (N, 3); NaN where an index is undefined (denominator 0)."""
    c = np.asarray(rgb, np.float64)
    red, green, blue = c[..., 0], c[..., 1], c[..., 2]
    n = normalised_rgb(rgb)
    with np.errstate(divide="ignore", invalid="ignore"):
        return {"exg": 2 * n[..., 1] - n[..., 0] - n[..., 2], "exr": 1.4 * n[..., 0] - n[..., 1],
                "gli": np.where(2 * green + red + blue != 0, (2 * green - red - blue) / (2 * green + red + blue), np.nan),
                "vari": np.where(green + red - blue != 0, (green - red) / (green + red - blue), np.nan),
                "ngrdi": np.where(green + red != 0, (green - red) / (green + red), np.nan)}


def _circular(hue: np.ndarray) -> tuple[float, float, float]:
    """Circular mean, median and std of angles in degrees."""
    out = _describe(hue, circular=True)
    return out["mean"], out["med"], out["std"]


def _describe(values: np.ndarray, circular: bool = False) -> dict:
    """mean, std, med, p10, p90 of a 1-D array (NaN left out); for angles, around the circular mean."""
    values = values[~np.isnan(values)]
    if len(values) == 0:
        return dict.fromkeys(FULL)
    if not circular:
        p10, med, p90 = np.percentile(values, [10, 50, 90])
        return {"mean": float(values.mean()), "std": float(values.std()), "med": float(med), "p10": float(p10), "p90": float(p90)}
    rad = np.radians(values)
    mean = np.degrees(np.arctan2(np.sin(rad).mean(), np.cos(rad).mean())) % 360
    around = (values - mean + 180) % 360 - 180  # deviations from the circular mean, in [-180, 180)
    p10, med, p90 = np.percentile(around, [10, 50, 90])
    return {"mean": float(mean), "std": float(around.std()), "med": float((mean + med) % 360),
            "p10": float((mean + p10) % 360), "p90": float((mean + p90) % 360)}


def stats(rgb: np.ndarray, prefix: str = "") -> dict:
    """Colour statistics over N pixels (N x 3 uint8 sRGB).

    Keys `<prefix><channel>_<stat>`: mean, std, med, p10, p90 for R, G, B, hsv_h, hsv_s, hsv_v, L, a, b, C, h;
    mean and std for r_norm, g_norm, b_norm, exg, exr, gli, vari, ngrdi; and `<prefix>n_px`.
    With no pixel every value is None and `n_px` is 0.
    """
    if len(rgb) == 0:
        return {**{f"{prefix}{k}": None for k in STAT_KEYS}, f"{prefix}n_px": 0}
    lab, hsv, norm = srgb_to_lab(rgb), srgb_to_hsv(rgb), normalised_rgb(rgb)
    chroma, hue = chroma_hue(lab)
    columns = {"R": rgb[:, 0].astype(np.float64), "G": rgb[:, 1].astype(np.float64), "B": rgb[:, 2].astype(np.float64),
               "hsv_h": hsv[:, 0], "hsv_s": hsv[:, 1], "hsv_v": hsv[:, 2], "L": lab[:, 0], "a": lab[:, 1], "b": lab[:, 2],
               "C": chroma, "h": hue, "r_norm": norm[:, 0], "g_norm": norm[:, 1], "b_norm": norm[:, 2], **vegetation_indices(rgb)}
    out = {}
    for name in FULL_CHANNELS:
        described = _describe(columns[name], circular=name in CIRCULAR)
        out.update({f"{prefix}{name}_{s}": described[s] for s in FULL})
    for name in SHORT_CHANNELS:
        described = _describe(columns[name])
        out.update({f"{prefix}{name}_{s}": described[s] for s in ("mean", "std")})
    out[f"{prefix}n_px"] = int(len(rgb))
    return out


def histograms(rgb: np.ndarray, cfg: dict) -> dict:
    """Fixed-bin histograms of HSV H, a* and b* over N pixels, each as a compact `count;count;...` string.

    cfg: `thresholds.leaf_colour.histogram`: {"hsv_h_bins" (over 0-360), "ab_bins", "ab_range": [low, high]}.
    Values outside the a*/b* range go into the first or last bin."""
    if len(rgb) == 0:
        return {"hist_hsv_h": None, "hist_a": None, "hist_b": None}
    lab, hue = srgb_to_lab(rgb), srgb_to_hsv(rgb)[:, 0]
    low, high = cfg["ab_range"]

    def counts(values: np.ndarray, bins: int, lo: float, hi: float) -> str:
        index = np.clip(((values - lo) / (hi - lo) * bins).astype(np.int64), 0, bins - 1)
        return ";".join(str(int(v)) for v in np.bincount(index, minlength=bins))

    return {"hist_hsv_h": counts(hue, int(cfg["hsv_h_bins"]), 0.0, 360.0),
            "hist_a": counts(lab[:, 1], int(cfg["ab_bins"]), low, high), "hist_b": counts(lab[:, 2], int(cfg["ab_bins"]), low, high)}


def usable_pixels(rgb: np.ndarray, mask: np.ndarray, params: dict, glare: bool) -> tuple[np.ndarray, dict]:
    """The pixels of a leaf that are measured for colour, and how many each rule excluded.

    rgb: H x W x 3 uint8 from the sRGB working image (a crop is fine), never the segmentation copy;
    mask: H x W bool, the cleaned mask. Rules, in this order:
    - a thin edge band (`edge_band_px`, erosion), to leave out edge pixels mixed with the background;
    - clipped pixels: any channel >= `clip_high` or every channel <= `clip_low`;
    - very dark shadow pixels: HSV value <= `dark_v_max`;
    - glare: HSV value >= `glare_v_min` and saturation <= `glare_s_max`. Skipped when `glare` is False:
      on a variegated leaf a white patch looks the same as glare, so only clipped pixels are excluded.
    -> (boolean H x W of the measured pixels, {"excluded_edge_px", "excluded_clipped_px", "excluded_dark_px",
        "excluded_glare_px"}).
    """
    band = int(params["edge_band_px"])
    inner = mask
    if band > 0:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * band + 1, 2 * band + 1))
        inner = cv2.erode(mask.astype(np.uint8), kernel, borderValue=0).astype(bool)
    high, low = rgb.max(axis=2).astype(np.float64), rgb.min(axis=2).astype(np.float64)
    value = high / 255.0
    clipped = inner & ((rgb >= params["clip_high"]).any(axis=2) | (rgb <= params["clip_low"]).all(axis=2))
    keep = inner & ~clipped
    dark = keep & (value <= params["dark_v_max"])
    keep = keep & ~dark
    glare_px = np.zeros_like(keep)
    if glare:
        saturation = np.where(high > 0, (high - low) / np.maximum(high, 1), 0.0)
        glare_px = keep & (value >= params["glare_v_min"]) & (saturation <= params["glare_s_max"])
        keep = keep & ~glare_px
    return keep, {"excluded_edge_px": int(mask.sum() - inner.sum()), "excluded_clipped_px": int(clipped.sum()),
                  "excluded_dark_px": int(dark.sum()), "excluded_glare_px": int(glare_px.sum())}


def delta_e2000(lab1, lab2) -> float:
    """CIEDE2000 colour difference (Sharma, Wu and Dalal 2005), kL = kC = kH = 1."""
    l1, a1, b1 = (float(v) for v in lab1)
    l2, a2, b2 = (float(v) for v in lab2)
    c_bar = (np.hypot(a1, b1) + np.hypot(a2, b2)) / 2
    g = 0.5 * (1 - np.sqrt(c_bar ** 7 / (c_bar ** 7 + 25.0 ** 7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360 if c1p else 0.0
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360 if c2p else 0.0
    dl, dc = l2 - l1, c2p - c1p
    if c1p * c2p == 0:
        dh = 0.0
    else:
        dh = h2p - h1p
        dh = dh - 360 if dh > 180 else dh + 360 if dh < -180 else dh
    dh_big = 2 * np.sqrt(c1p * c2p) * np.sin(np.radians(dh / 2))
    l_bar, c_bar_p = (l1 + l2) / 2, (c1p + c2p) / 2
    if c1p * c2p == 0:
        h_bar = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        h_bar = (h1p + h2p) / 2
    else:
        h_bar = (h1p + h2p + 360) / 2 if h1p + h2p < 360 else (h1p + h2p - 360) / 2
    t = (1 - 0.17 * np.cos(np.radians(h_bar - 30)) + 0.24 * np.cos(np.radians(2 * h_bar))
         + 0.32 * np.cos(np.radians(3 * h_bar + 6)) - 0.20 * np.cos(np.radians(4 * h_bar - 63)))
    d_theta = 30 * np.exp(-((h_bar - 275) / 25) ** 2)
    r_c = 2 * np.sqrt(c_bar_p ** 7 / (c_bar_p ** 7 + 25.0 ** 7))
    s_l = 1 + 0.015 * (l_bar - 50) ** 2 / np.sqrt(20 + (l_bar - 50) ** 2)
    s_c, s_h = 1 + 0.045 * c_bar_p, 1 + 0.015 * c_bar_p * t
    r_t = -np.sin(np.radians(2 * d_theta)) * r_c
    return float(np.sqrt((dl / s_l) ** 2 + (dc / s_c) ** 2 + (dh_big / s_h) ** 2 + r_t * (dc / s_c) * (dh_big / s_h)))


def variegation_split(rgb: np.ndarray, params: dict) -> dict:
    """Split a variegated leaf's pixels (N x 3 uint8) into `pattern` (pale) and `green`. Method: ASSUMED.

    Two-cluster k-means in (L*, C*), started from the 10th and 90th percentile of L*, a fixed number of
    iterations (`kmeans_iterations`), on at most `kmeans_max_px` evenly spaced pixels; every pixel is
    then given to the nearer centre. The pale cluster (higher L*) is the pattern. When the two clusters'
    mean colours are closer than `single_tone_max_dE` (CIEDE2000) the leaf is `single_tone` and is not
    split. This has not been checked against human-marked variegation.
    -> {"tone": "two_tone" | "single_tone", "pattern": bool N or None, "pattern_fraction": float or None,
        "cluster_dE": float or None}
    """
    if len(rgb) < 2:
        return {"tone": "single_tone", "pattern": None, "pattern_fraction": None, "cluster_dE": None}
    lab = srgb_to_lab(rgb)
    points = np.stack([lab[:, 0], np.hypot(lab[:, 1], lab[:, 2])], axis=1)
    step = max(1, len(points) // int(params["kmeans_max_px"]))
    sample = points[::step]
    low, high = np.percentile(sample[:, 0], [10, 90])
    centres = np.array([sample[np.argmin(np.abs(sample[:, 0] - low))], sample[np.argmin(np.abs(sample[:, 0] - high))]])
    for _ in range(int(params["kmeans_iterations"])):
        nearest = np.argmin(((sample[:, None, :] - centres[None]) ** 2).sum(axis=2), axis=1)
        if not (nearest == 0).any() or not (nearest == 1).any():
            break
        centres = np.array([sample[nearest == k].mean(axis=0) for k in (0, 1)])
    pale = int(np.argmax(centres[:, 0]))
    to_pale = ((points - centres[pale]) ** 2).sum(axis=1)
    to_green = ((points - centres[1 - pale]) ** 2).sum(axis=1)
    pattern = to_pale < to_green
    if pattern.all() or not pattern.any():
        return {"tone": "single_tone", "pattern": None, "pattern_fraction": None, "cluster_dE": None}
    distance = delta_e2000(lab[pattern].mean(axis=0), lab[~pattern].mean(axis=0))
    if distance < params["single_tone_max_dE"]:
        return {"tone": "single_tone", "pattern": None, "pattern_fraction": None, "cluster_dE": distance}
    return {"tone": "two_tone", "pattern": pattern, "pattern_fraction": float(pattern.mean()), "cluster_dE": distance}
