"""Section 2: an automatic group proposal per canopy (variegated / non_variegated / unknown).

Canopy features from its kept leaves (pixels of the sRGB work image, glare / clipped / dark / edge pixels left
out by the Step 3 rules): pixel-weighted pale share (Step 3 section 7.8 two-cluster k-means in L*, C* per leaf),
median chroma C*, share of bright low-saturation pixels. Then 2-cluster k-means (seed fixed) on the z-scored
features; the cluster with the larger mean pale share is `variegated`. Near the boundary -> `unknown`.
`group_source = auto_colour_cluster`. Never a human answer.
"""

import numpy as np
from sklearn.cluster import KMeans

from phone_analysis import colour, masks

FEATURES = ("pale_share", "chroma_median", "bright_lowsat_share")
GROUP_SOURCE = "auto_colour_cluster"


def canopy_features(rgb: np.ndarray, leaf_polygons_work: list[list], pixel_params: dict, var_params: dict, bright: dict) -> dict:
    """rgb: the work image (H x W x 3 uint8). leaf_polygons_work: per kept leaf, its polygons in work pixels."""
    size = (rgb.shape[1], rgb.shape[0])
    pale = total = 0
    chroma_all, bright_all = [], 0
    leaves = 0
    for polygons in leaf_polygons_work:
        mask, (ox, oy) = masks.crop_mask(polygons, size, pad=int(pixel_params["edge_band_px"]) + 2)
        crop = rgb[oy:oy + mask.shape[0], ox:ox + mask.shape[1]]
        keep, _ = colour.usable_pixels(crop, mask, pixel_params, glare=True)
        px = crop[keep]
        if len(px) < 2:
            continue
        leaves += 1
        split = colour.variegation_split(px, var_params)
        if split["tone"] == "two_tone":
            pale += int(split["pattern"].sum())
        total += len(px)
        lab = colour.srgb_to_lab(px)
        chroma = np.hypot(lab[:, 1], lab[:, 2])
        chroma_all.append(chroma)
        bright_all += int(((lab[:, 0] >= bright["L_min"]) & (chroma <= bright["C_max"])).sum())
    if not total:
        return {"pale_share": None, "chroma_median": None, "bright_lowsat_share": None, "leaves_measured": 0, "pixels": 0}
    return {"pale_share": pale / total, "chroma_median": float(np.median(np.concatenate(chroma_all))),
            "bright_lowsat_share": bright_all / total, "leaves_measured": leaves, "pixels": int(total)}


def cluster(rows: list[dict], cfg: dict) -> list[dict]:
    """rows: [{"canopy_id", "pale_share", "chroma_median", "bright_lowsat_share", "leaves_measured"}].
    -> the same rows with `canopy_group`, `group_source`, `distance_ratio`, `cluster`, `group_reason`."""
    out = [dict(r) for r in rows]
    usable = [r for r in out if r["leaves_measured"] >= cfg["min_leaves"] and r["pale_share"] is not None]
    for r in out:
        r.update({"canopy_group": "unknown", "group_source": GROUP_SOURCE, "distance_ratio": None, "cluster": None,
                  "group_reason": "too_few_leaves"})
    if len(usable) < cfg["clusters"]:
        return out
    x = np.array([[r[f] for f in FEATURES] for r in usable], np.float64)
    mean, std = x.mean(axis=0), x.std(axis=0)
    z = (x - mean) / np.where(std > 0, std, 1.0)
    model = KMeans(n_clusters=cfg["clusters"], random_state=cfg["seed"], n_init=cfg["n_init"]).fit(z)
    pale_mean = [x[model.labels_ == k, 0].mean() for k in range(cfg["clusters"])]
    variegated = int(np.argmax(pale_mean))
    distances = np.linalg.norm(z[:, None, :] - model.cluster_centers_[None], axis=2)
    for r, label, dist in zip(usable, model.labels_, distances):
        own, other = dist[label], dist[1 - label]
        ratio = float(own / other) if other > 0 else 1.0
        r["cluster"], r["distance_ratio"] = int(label), round(ratio, 4)
        if ratio > cfg["boundary_ratio"]:
            r["canopy_group"], r["group_reason"] = "unknown", "near_cluster_boundary"
        else:
            r["canopy_group"], r["group_reason"] = ("variegated" if label == variegated else "non_variegated"), None
    return out
