"""Photo quality, recorded only (Step 3 rev 2, section 2).

Values of the whole sRGB image. They never drop, correct or re-rank a photo: they are written to
`photo_quality.csv` so that a reader can see under what conditions a photo was taken.

- brightness: mean, std and a fixed-bin histogram of the grey channel (ITU-R BT.601 luma);
- clipped share: pixels with any channel at 0, and with any channel at 255;
- glare share: HSV value >= `glare_v_min` and saturation <= `glare_s_max` (the thresholds of the
  measurement pixels, `thresholds.leaf_colour.pixels`);
- blur: variance of the Laplacian of the grey channel (lower = blurrier; no threshold is applied);
- noise: std of the grey channel inside a background region (pixels outside every canopy), None when
  no background is given or found;
- illuminant estimate: the grey-world mean colour of the whole image, labelled `estimate_grey_world`.
  It is not a reference colour and nothing is corrected with it.
"""

import cv2
import numpy as np

ILLUMINANT_LABEL = "estimate_grey_world"


def measure(rgb: np.ndarray, pixels: dict, bins: int, background: np.ndarray | None = None) -> dict:
    """rgb: H x W x 3 uint8 (the sRGB working image). pixels: `thresholds.leaf_colour.pixels`.
    background: H x W bool, True outside every canopy, or None."""
    grey = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    histogram = np.bincount((grey.astype(np.int32) * bins // 256).ravel(), minlength=bins)
    high, low = rgb.max(axis=2).astype(np.float64), rgb.min(axis=2).astype(np.float64)
    saturation = np.where(high > 0, (high - low) / np.maximum(high, 1), 0.0)
    glare = (high / 255.0 >= pixels["glare_v_min"]) & (saturation <= pixels["glare_s_max"])
    total = grey.size
    noise = None
    if background is not None and background.any():
        noise = float(grey[background].std())
    means = rgb.reshape(-1, 3).mean(axis=0)
    return {"brightness_mean": float(grey.mean()), "brightness_std": float(grey.std()),
            "brightness_hist": ";".join(str(int(v)) for v in histogram), "brightness_hist_bins": bins,
            "clipped_low_share": float((rgb == 0).any(axis=2).sum() / total),
            "clipped_high_share": float((rgb == 255).any(axis=2).sum() / total),
            "glare_share": float(glare.sum() / total),
            "blur_laplacian_var": float(cv2.Laplacian(grey, cv2.CV_64F).var()),
            "noise_std_background": noise, "background_px": None if background is None else int(background.sum()),
            "illuminant_r": float(means[0]), "illuminant_g": float(means[1]), "illuminant_b": float(means[2]),
            "illuminant_label": ILLUMINANT_LABEL}
