"""GLCM texture of a leaf (Step 3 rev 2, section 8).

Grey-level co-occurrence matrix (Haralick, Shanmugam and Dinstein 1973, "Textural features for image
classification", IEEE Trans. SMC 3(6):610-621) of the grey channel inside a mask:
the grey values are quantised to `levels`, pixel pairs are counted at each declared distance and
angle, only when BOTH pixels are inside the mask, the matrix is made symmetric and normalised, and
four properties are averaged over all distances and angles:

    contrast     sum P(i,j) (i - j)^2
    energy       sqrt(sum P(i,j)^2)
    homogeneity  sum P(i,j) / (1 + (i - j)^2)
    correlation  sum (i - mu_i)(j - mu_j) P(i,j) / (sigma_i sigma_j); 1 when the patch is flat

The values depend on `levels`, the distances and the angles, so these are recorded with every run.
They come from the uncorrected image, like the colour values.
"""

import numpy as np

PROPERTIES = ("contrast", "energy", "homogeneity", "correlation")


def glcm(levels_image: np.ndarray, mask: np.ndarray, distance: int, angle_deg: float, levels: int) -> np.ndarray | None:
    """Symmetric, normalised co-occurrence matrix of quantised values inside the mask; None when no pair is inside."""
    dy, dx = int(round(-distance * np.sin(np.radians(angle_deg)))), int(round(distance * np.cos(np.radians(angle_deg))))
    height, width = levels_image.shape
    y0, y1 = max(0, -dy), min(height, height - dy)
    x0, x1 = max(0, -dx), min(width, width - dx)
    if y1 <= y0 or x1 <= x0:
        return None
    a, b = levels_image[y0:y1, x0:x1], levels_image[y0 + dy:y1 + dy, x0 + dx:x1 + dx]
    both = mask[y0:y1, x0:x1] & mask[y0 + dy:y1 + dy, x0 + dx:x1 + dx]
    if not both.any():
        return None
    counts = np.bincount(a[both].astype(np.int64) * levels + b[both], minlength=levels * levels).reshape(levels, levels).astype(np.float64)
    counts += counts.T
    return counts / counts.sum()


def properties(p: np.ndarray) -> dict:
    levels = p.shape[0]
    i, j = np.mgrid[:levels, :levels]
    diff = (i - j).astype(np.float64)
    mu_i, mu_j = (i * p).sum(), (j * p).sum()
    sigma_i, sigma_j = np.sqrt((((i - mu_i) ** 2) * p).sum()), np.sqrt((((j - mu_j) ** 2) * p).sum())
    correlation = 1.0 if sigma_i * sigma_j < 1e-12 else float((((i - mu_i) * (j - mu_j)) * p).sum() / (sigma_i * sigma_j))
    return {"contrast": float((p * diff ** 2).sum()), "energy": float(np.sqrt((p ** 2).sum())),
            "homogeneity": float((p / (1 + diff ** 2)).sum()), "correlation": correlation}


def features(grey: np.ndarray, mask: np.ndarray, cfg: dict) -> dict:
    """`glcm_contrast`, `glcm_energy`, `glcm_homogeneity`, `glcm_correlation` of the masked grey patch
    (uint8), averaged over the declared distances and angles; None for each when no pixel pair is inside.

    cfg: the config `thresholds.leaf_colour.texture`: {"levels", "distances_px", "angles_deg"}."""
    levels = int(cfg["levels"])
    quantised = (grey.astype(np.int32) * levels // 256).astype(np.int64)
    found = []
    for distance in cfg["distances_px"]:
        for angle in cfg["angles_deg"]:
            matrix = glcm(quantised, mask, int(distance), float(angle), levels)
            if matrix is not None:
                found.append(properties(matrix))
    if not found:
        return {f"glcm_{name}": None for name in PROPERTIES}
    return {f"glcm_{name}": float(np.mean([f[name] for f in found])) for name in PROPERTIES}
