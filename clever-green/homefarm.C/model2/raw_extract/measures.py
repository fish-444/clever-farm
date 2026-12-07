"""New geometry and statistics for raw_extract (model2/CONTRACT.md section 4).

Pure numpy / OpenCV / scikit-image. No model, no biological threshold, no class. Everything is PROJECTED 2D image
geometry: pixels, x right, y down. Angles: axial 0-180 or directional 0-360, 0 = +x, measured towards +y (down).
"""
import cv2
import numpy as np

P9 = (1, 5, 10, 25, 50, 75, 90, 95, 99)


def r(v, nd=3):
    """Round to plain Python numbers (lists for arrays); NaN / inf -> None."""
    if v is None:
        return None
    a = np.asarray(v, dtype=np.float64)
    if a.ndim == 0:
        return round(float(a), nd) if np.isfinite(a) else None
    return [r(x, nd) for x in a]


def pcts(x, nd=3, qs=P9):
    x = np.asarray(x, np.float64)
    x = x[np.isfinite(x)]
    return r(np.percentile(x, qs), nd) if len(x) else None


def largest_contour(mask) -> np.ndarray:
    """Outer contour of the largest part, N x 2 float (x, y), clockwise on screen (y down)."""
    cs, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea)[:, 0, :].astype(np.float64)
    x, y = c[:, 0], c[:, 1]
    if np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y) < 0:      # shoelace > 0 = clockwise when y points down
        c = c[::-1]
    return c


def frame(tip, base):
    """Tip-axis frame: origin = tip, u = unit vector tip -> base, n = u turned +90 deg, length in px."""
    tip, base = np.asarray(tip, np.float64), np.asarray(base, np.float64)
    length = max(float(np.hypot(*(base - tip))), 1e-9)
    u = (base - tip) / length
    return tip, u, np.array([-u[1], u[0]]), length


def ts(xs, ys, fr):
    """-> (t = position along the axis, 0 at the tip, 1 at the base; s = signed px across)."""
    tip, u, n, length = fr
    p = np.stack([xs, ys], 1).astype(np.float64) - tip
    return p @ u / length, p @ n


def morphology(mask, box, base: dict) -> dict:
    """base = phone_analysis.masks.shape(mask) (existing values, unchanged); adds Feret, axes, convexity, occupancy."""
    ys, xs = np.nonzero(mask)
    area = len(xs)
    c = largest_contour(mask)
    hull = cv2.convexHull(c.astype(np.float32))[:, 0, :].astype(np.float64)
    d = np.hypot(hull[:, None, 0] - hull[None, :, 0], hull[:, None, 1] - hull[None, :, 1])
    edge = np.roll(hull, -1, 0) - hull
    norm = np.hypot(edge[:, 0], edge[:, 1])
    ok = norm > 0
    nrm = np.stack([-edge[ok, 1], edge[ok, 0]], 1) / norm[ok, None]
    widths = np.abs((hull[None, :, :] - hull[ok][:, None, :]) @ nrm[:, :, None])[:, :, 0].max(1)   # width seen along each hull edge
    cov = np.cov(np.stack([xs, ys]).astype(np.float64)) if area > 1 else np.zeros((2, 2))
    val, vec = np.linalg.eigh(cov)
    across = (np.stack([xs, ys], 1) - [xs.mean(), ys.mean()]) @ vec[:, 0]
    hull_perim = float(cv2.arcLength(hull.astype(np.float32), True))
    per = base["perimeter_px"]
    fmax, fmin = float(d.max()), float(widths.min()) if len(widths) else None
    return {"area_px": area, "perimeter_px": r(per, 1), "centroid_xy": r([xs.mean(), ys.mean()], 1),
            "equiv_radius_px": r(np.sqrt(area / np.pi), 2),
            "major_axis_px": r(4 * np.sqrt(max(val[1], 0)), 1), "minor_axis_px": r(4 * np.sqrt(max(val[0], 0)), 1),
            "principal_axis_axial_deg": r(base["orientation_deg"], 2),
            "feret_max_px": r(fmax, 1), "feret_min_px": r(fmin, 1),
            "max_projected_width_px": r(across.max() - across.min() + 1, 1),
            "aspect_ratio": r(fmax / fmin, 4) if fmin else None,
            "convex_area_px": r(base["convex_area_px"], 1), "convex_perimeter_px": r(hull_perim, 1),
            "convexity": r(hull_perim / per, 4) if per else None, "solidity": r(base["solidity"], 4),
            "circularity": r(base["circularity"], 4), "eccentricity": r(base["eccentricity"], 4),
            "bbox_occupancy": r(area / max((box[2] - box[0]) * (box[3] - box[1]), 1e-9), 4)}


def mask_quality(mask, cleaned, near) -> dict:
    """Continuous values only. mask = the mask used (after the existing overlap rule), any crop; cleaned = masks.clean
    of it; near = bool map of the same crop, True within the existing edge rule's distance of the PHOTO border."""
    m = mask.astype(np.uint8)
    n, _, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    area = int(m.sum())
    boundary = mask & ~cv2.erode(m, np.ones((3, 3), np.uint8), borderValue=0).astype(bool)
    return {"visible_mask_area_px": area, "n_fragments": n - 1,
            "largest_part_share": r(stats[1:, cv2.CC_STAT_AREA].max() / area, 4) if n > 1 else None,
            "border_contact_frac": r((boundary & near).sum() / max(boundary.sum(), 1), 4),
            "cleanup_change_share": r((mask ^ cleaned).sum() / max(area, 1), 4)}


def resample(c, start_xy, n: int) -> np.ndarray:
    """Closed contour -> n points uniform in arc length, starting at the contour point nearest start_xy."""
    c = np.roll(c, -int(np.argmin(np.hypot(*(c - np.asarray(start_xy, np.float64)).T))), 0)
    closed = np.vstack([c, c[:1]])
    arc = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(closed, axis=0).T))])
    at = np.linspace(0, arc[-1], n, endpoint=False)
    return np.stack([np.interp(at, arc, closed[:, 0]), np.interp(at, arc, closed[:, 1])], 1)


def curvature(pts, window: int) -> np.ndarray:
    """Signed curvature (1/px) of a closed, arc-length-uniform contour after a circular moving average of `window` points."""
    k = np.ones(window) / window
    pad = window // 2
    sm = np.stack([np.convolve(np.concatenate([pts[-pad:, i], pts[:, i], pts[:pad, i]]), k, "same")[pad:len(pts) + pad]
                   for i in (0, 1)], 1) if window > 1 else pts
    d1 = (np.roll(sm, -1, 0) - np.roll(sm, 1, 0)) / 2
    d2 = np.roll(sm, -1, 0) - 2 * sm + np.roll(sm, 1, 0)
    return (d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]) / np.maximum((d1 ** 2).sum(1) ** 1.5, 1e-12)


def contour_block(mask, tip, base, n: int, smooth_frac: float, bins: int = 10) -> tuple[dict, dict]:
    """-> (scalars, arrays). mask in photo pixels (any crop is the caller's business: pass offsets in tip / base)."""
    c = largest_contour(mask)
    ys, xs = np.nonzero(mask)
    area, cen = len(xs), np.array([xs.mean(), ys.mean()])
    fr = frame(tip, base)
    pts = resample(c, tip, n)
    _, u, nn, _ = fr
    rot = np.stack([-u, -nn])                                   # rows: +x = base -> tip direction
    normalised = (pts - cen) @ rot.T / np.sqrt(area)
    window = max(1, int(round(smooth_frac * n)))
    kap = curvature(pts, window)
    t, s = ts(xs, ys, fr)
    left, right = int((s < 0).sum()), int((s > 0).sum())
    # mirror about the tip axis: p' = tip + R (p - tip), R = 2 u u^T - I  (its own inverse)
    refl = 2 * np.outer(u, u) - np.eye(2)
    affine = np.hstack([refl, (fr[0] - refl @ fr[0])[:, None]])
    mirror = cv2.warpAffine(mask.astype(np.uint8), affine, mask.shape[::-1], flags=cv2.INTER_NEAREST).astype(bool)
    lo, hi = t.min(), t.max()
    b = np.minimum(((t - lo) / max(hi - lo, 1e-9) * bins).astype(int), bins - 1)
    width = [float(s[b == i].max() - s[b == i].min() + 1) if (b == i).any() else np.nan for i in range(bins)]
    radial = np.hypot(*(c - cen).T)
    hull_perim = cv2.arcLength(cv2.convexHull(c.astype(np.float32)), True)
    ks = kap * np.sqrt(area)
    scalars = {"n_points": n, "smoothing_window_points": window,
               "curvature_signed_percentiles_per_px": pcts(kap, 5),
               "curvature_signed_percentiles_x_sqrt_area": pcts(ks, 3),
               "curvature_histogram_x_sqrt_area": np.histogram(np.clip(ks, -10, 10), bins=20, range=(-10, 10))[0].tolist(),
               "symmetry_mirror_iou": r((mask & mirror).sum() / max((mask | mirror).sum(), 1), 4),
               "symmetry_left_right_area_ratio": r(left / right, 4) if right else None,
               "width_profile_px": r(width, 1),
               "boundary_perimeter_over_hull_perimeter": r(len(c) and cv2.arcLength(c.astype(np.float32), True) / hull_perim, 4),
               "boundary_radial_std_over_mean": r(radial.std() / radial.mean(), 4)}
    return scalars, {"contour_resampled_xy": pts.astype(np.float32), "contour_normalised": normalised.astype(np.float32),
                     "contour_full_xy": c.astype(np.int32)}


def leaf_points(mask, tip, base, lobe_axis_share: float) -> dict:
    """Derived leaf points in photo px: {name: (x, y) or None}. Geometry only; none of them is anatomy."""
    ys, xs = np.nonzero(mask)
    fr = frame(tip, base)
    tipp, u, n, length = fr
    t, s = ts(xs, ys, fr)
    row = np.round(t * length).astype(int)
    row -= row.min()
    smin = np.full(row.max() + 1, np.inf)
    smax = np.full(row.max() + 1, -np.inf)
    np.minimum.at(smin, row, s)
    np.maximum.at(smax, row, s)
    w = int(np.argmax(smax - smin))
    tw = (w + np.round(t * length).astype(int).min()) / length
    out = {"max_width_a": tipp + tw * length * u + smin[w] * n, "max_width_b": tipp + tw * length * u + smax[w] * n}
    cen = np.array([xs.mean(), ys.mean()])
    _, _, vt = np.linalg.svd((np.stack([xs, ys], 1) - cen)[:: max(1, len(xs) // 200000)], full_matrices=False)
    along = (np.stack([xs, ys], 1) - cen) @ vt[0]
    out["central_axis_a"], out["central_axis_b"] = cen + along.min() * vt[0], cen + along.max() * vt[0]
    # lobe end points: the two hull points around the deepest convexity defect on the base side of the axis
    c = largest_contour(mask).astype(np.int32)
    out["lobe_endpoint_a"] = out["lobe_endpoint_b"] = None
    sinus_depth = None
    hull = cv2.convexHull(c, returnPoints=False)
    try:
        defects = cv2.convexityDefects(c, np.sort(hull, axis=0)[::-1] if hull[0] < hull[-1] else hull)
    except cv2.error:                                  # self-intersecting contour: no defects available
        defects = None
    if defects is not None and len(defects):
        defects = np.asarray(defects).reshape(-1, 4)      # (N,1,4) in OpenCV 4, (N,4) in OpenCV 5
        far = c[defects[:, 2]]
        tf, _ = ts(far[:, 0], far[:, 1], fr)
        rows = defects[tf > lobe_axis_share]
        if len(rows):
            a, b, _, depth = rows[np.argmax(rows[:, 3])]
            out["lobe_endpoint_a"], out["lobe_endpoint_b"], sinus_depth = c[a].astype(float), c[b].astype(float), depth / 256.0
    return out, sinus_depth


def skeleton_block(mask, origin_xy, og) -> tuple[dict, dict]:
    """og = phone_analysis.organ_graph (existing Zhang + skan graph, no prune). -> (scalars, arrays)."""
    import networkx as nx
    skel, dist = og.skeleton(mask)
    g = og.graph(skel, dist, origin_xy)
    lengths = [p["length_px"] for p in g["paths"]]
    graph = nx.Graph()
    for p in g["paths"]:
        if "loop" not in (p["src"], p["dst"]) and p["src"] != p["dst"]:
            old = graph.get_edge_data(p["src"], p["dst"], {"weight": np.inf})["weight"]
            graph.add_edge(p["src"], p["dst"], weight=min(old, p["length_px"]))
    longest = max(lengths, default=0.0)
    for comp in nx.connected_components(graph):
        # shortcut: two-pass farthest-node search is exact only for a tree; a skeleton with loops gets a lower bound
        far = max(nx.single_source_dijkstra_path_length(graph, next(iter(sorted(comp)))).items(), key=lambda kv: (kv[1], kv[0]))[0]
        longest = max(longest, max(nx.single_source_dijkstra_path_length(graph, far).values()))
    seg, turn = [], []
    for p in g["paths"]:
        xy = np.asarray(p["coords"])[::5]
        if len(xy) < 2:
            continue
        dxy = np.diff(xy, axis=0)
        ang = np.degrees(np.arctan2(dxy[:, 1], dxy[:, 0]))
        seg.append(np.stack([ang % 180, np.hypot(dxy[:, 0], dxy[:, 1])], 1))
        if len(ang) > 1:
            turn.append(np.abs((np.diff(ang) + 180) % 360 - 180) / np.hypot(dxy[1:, 0], dxy[1:, 1]))
    seg = np.vstack(seg) if seg else np.zeros((0, 2))
    rr, cc = np.nonzero(skel)
    scalars = {"n_endpoints": len(g["endpoints"]), "n_branch_points": len(g["junction_regions"]), "n_branches": len(g["paths"]),
               "total_length_px": r(sum(lengths), 1), "longest_path_length_px": r(longest, 1),
               "fragmentation": int(cv2.connectedComponents(skel.astype(np.uint8), connectivity=8)[0] - 1),
               "branch_length_percentiles": pcts(lengths, 1),
               "local_orientation_axial_hist": r(np.histogram(seg[:, 0], bins=12, range=(0, 180), weights=seg[:, 1])[0], 1),
               "path_curvature_percentiles_deg_per_px": pcts(np.concatenate(turn), 3) if turn else None}
    arrays = {"skeleton_xy": np.stack([cc + origin_xy[0], rr + origin_xy[1]], 1).astype(np.int32),
              "skeleton_width_px": (2 * dist[rr, cc]).astype(np.float16)}
    return scalars, arrays


def hue_stats(h_deg) -> dict:
    """Circular statistics of hue angles (degrees): mean, resultant length, circular std, percentiles on the arc around the mean."""
    rad = np.radians(np.asarray(h_deg, np.float64))
    sin, cos = np.sin(rad).mean(), np.cos(rad).mean()
    mean, res = np.degrees(np.arctan2(sin, cos)) % 360, float(np.hypot(sin, cos))
    around = (np.asarray(h_deg) - mean + 180) % 360 - 180
    return {"hue_circular_mean_deg": r(mean, 2), "hue_resultant_length": r(res, 4),
            "hue_circular_std_deg": r(np.degrees(np.sqrt(-2 * np.log(max(res, 1e-12)))), 2),
            "hue_percentiles_deg_unwrapped": r(mean + np.percentile(around, P9), 2)}


def binned(index, n_bins: int, lab, de) -> dict:
    """Mean L*, a*, b*, dE2000 and pixel count per region index (0 .. n_bins-1); empty region -> None."""
    n = np.bincount(index, minlength=n_bins).astype(np.float64)
    mean = lambda v: r(np.where(n > 0, np.bincount(index, weights=v, minlength=n_bins) / np.maximum(n, 1), np.nan), 2)
    return {"n_px": n.astype(int).tolist(), "L_mean": mean(lab[:, 0]), "a_mean": mean(lab[:, 1]), "b_mean": mean(lab[:, 2]),
            "de2000_mean": mean(de)}


def circ(deg, period: float) -> dict:
    """Circular mean / resultant length of angles with the given period (180 = axial, 360 = directional)."""
    deg = np.asarray(deg, np.float64)
    if not len(deg):
        return {"n": 0, "mean_deg": None, "resultant_length": None}
    rad = np.radians(deg * 360.0 / period)
    sin, cos = np.sin(rad).mean(), np.cos(rad).mean()
    return {"n": len(deg), "mean_deg": r((np.degrees(np.arctan2(sin, cos)) % 360) * period / 360.0, 2),
            "resultant_length": r(np.hypot(sin, cos), 4)}


# ---------------------------------------------------------------- texture candidates (extended; timed in the dry run, O15)
def lbp_hist(grey, mask) -> list:
    from skimage.feature import local_binary_pattern
    code = local_binary_pattern(grey, 8, 1, "uniform")[mask]
    return r(np.bincount(code.astype(int), minlength=10) / max(len(code), 1), 4)


def lag_stats(img, valid, lags=(1, 2, 4, 8)) -> dict:
    """Global Moran's I and semivariance at fixed pixel lags (x and y neighbours pooled). img: 2-D float, valid: 2-D bool."""
    z = np.where(valid, img - img[valid].mean(), 0.0)
    var = float((z[valid] ** 2).mean())
    moran, gamma = [], []
    for d in lags:
        num = cnt = sq = 0.0
        for a, b, va, vb in ((z[:, :-d], z[:, d:], valid[:, :-d], valid[:, d:]), (z[:-d], z[d:], valid[:-d], valid[d:])):
            both = va & vb
            num += float((a * b)[both].sum())
            sq += float(((a - b) ** 2)[both].sum())
            cnt += float(both.sum())
        moran.append(num / cnt / var if cnt and var else np.nan)
        gamma.append(sq / cnt / 2 if cnt else np.nan)
    return {"lags_px": list(lags), "morans_i": r(moran, 4), "semivariance": r(gamma, 4)}


def gradient_pcts(img, valid) -> list:
    gx, gy = cv2.Sobel(img, cv2.CV_32F, 1, 0, ksize=3) / 8, cv2.Sobel(img, cv2.CV_32F, 0, 1, ksize=3) / 8
    inner = cv2.erode(valid.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)   # Sobel must not cross the mask edge
    return pcts(np.hypot(gx, gy)[inner], 3)


if __name__ == "__main__":      # self-check on shapes with known answers
    yy, xx = np.mgrid[:400, :400]
    disc = (xx - 200) ** 2 + (yy - 200) ** 2 <= 100 ** 2
    c = largest_contour(disc)
    k = curvature(resample(c, (300, 200), 64), 3)       # ~10 px spacing, as on a real leaf; 2-3 px spacing is staircase noise
    assert abs(np.median(k) - 0.01) < 0.002 and (k > 0).mean() > 0.95, (np.median(k), (k > 0).mean())   # clockwise, R = 100 -> +1/100
    rect = np.zeros((300, 500), bool)
    rect[100:200, 100:400] = True                                         # 300 x 100
    from types import SimpleNamespace
    base = {"perimeter_px": 796.0, "orientation_deg": 0.0, "convex_area_px": 29601.0, "solidity": 1.0, "circularity": 0.59, "eccentricity": 0.94}
    m = morphology(rect, (100, 100, 400, 200), base)
    assert abs(m["feret_min_px"] - 99) < 1.5 and abs(m["feret_max_px"] - np.hypot(299, 99)) < 1.5, m
    s, a = contour_block(rect, (100, 150), (399, 150), 128, 0.02)
    assert s["symmetry_mirror_iou"] > 0.97 and abs(s["symmetry_left_right_area_ratio"] - 1) < 0.05, s
    assert a["contour_resampled_xy"].shape == (128, 2) and abs(a["contour_normalised"][0, 0] - 0.86) < 0.03, a["contour_normalised"][0]
    pts, _ = leaf_points(rect, (100, 150), (399, 150), 0.5)
    assert abs(np.hypot(*(pts["max_width_a"] - pts["max_width_b"])) - 99) < 1.5
    noise = np.random.default_rng(0).normal(size=(200, 200))
    assert abs(lag_stats(noise, np.ones_like(noise, bool))["morans_i"][0]) < 0.05
    ramp = np.tile(np.arange(200.0), (200, 1))
    assert lag_stats(ramp, np.ones_like(ramp, bool))["morans_i"][0] > 0.9
    assert circ([10, 170], 180)["resultant_length"] > 0.9 and circ([10, 190], 360)["resultant_length"] < 0.01 < 0.99 < circ([10, 190], 180)["resultant_length"]
    print("measures self-check ok")
