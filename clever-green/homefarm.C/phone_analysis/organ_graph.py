"""Axial-organ geometry for one image (decision C39, prompt of 2026-11-29, phase G1): masks from drawn lines,
skeletons, a skeleton graph, pruning with recorded reasons, and blade base / tip candidates.

Rules this module keeps (prompt sections 3 and 4):
- Each axial mask is skeletonised ON ITS OWN (`skeletonize(method="zhang")`), never the whole plant silhouette.
- Masks are never closed or dilated to make separate pieces look connected: a petiole hidden behind a leaf stays two
  pieces, and nothing here bridges a gap.
- A skeleton junction is an image-topology observation, not an anatomical branch. Neighbouring junction pixels are
  merged into one junction region first.
- Width is the IMAGE-PLANE width in pixels (2 x the medial-axis distance), never a physical diameter.
- Pruning never removes a branch only because it is short: a terminal branch is pruned only when it does not stick out
  of its parent's width (protrusion < spur_ratio x the junction radius) AND no owner keypoint supports its end.
  Both the raw and the pruned graph are returned, with the reason for every pruned branch.
- Skeleton pixels inside an exclusion region (wire grid, support stick, drawn by the owner) are not petiole
  candidates: they are removed before the graph and counted.

Coordinates: functions work in the pixels of the array they are given (row/column only inside the array code);
everything returned as points is [x, y]. `Frame` maps item pixels (a crop, possibly resized) to the
orientation-applied original photo and back.
"""

from dataclasses import dataclass

import cv2
import numpy as np

PROV_HUMAN = "human"
PROV_GEOMETRIC = "geometric_candidate"


# ---------------------------------------------------------------- coordinates
@dataclass(frozen=True)
class Frame:
    """photo = origin + item / scale. origin: the crop's top-left corner in photo pixels; scale = item px per photo px."""

    x0: float = 0.0
    y0: float = 0.0
    scale: float = 1.0

    def to_photo(self, points) -> np.ndarray:
        p = np.asarray(points, np.float64).reshape(-1, 2)
        return p / self.scale + [self.x0, self.y0]

    def to_item(self, points) -> np.ndarray:
        p = np.asarray(points, np.float64).reshape(-1, 2)
        return (p - [self.x0, self.y0]) * self.scale

    def describe(self) -> dict:
        return {"photo_from_item": "x_photo = x0 + x_item / scale, y_photo = y0 + y_item / scale", "x0": self.x0, "y0": self.y0, "scale": self.scale}


# ---------------------------------------------------------------- masks
def line_mask(shape: tuple[int, int], points, width_px: float) -> np.ndarray:
    """H x W bool: a drawn polyline with a width (round caps and joins). Points [x, y] in the array's pixels."""
    out = np.zeros(shape, np.uint8)
    p = np.round(np.asarray(points, np.float64)).astype(np.int32).reshape(-1, 2)
    width = max(1, int(round(width_px)))
    if len(p) == 1:
        cv2.circle(out, tuple(int(v) for v in p[0]), max(1, width // 2), 1, -1)
    else:
        cv2.polylines(out, [p], False, 1, thickness=width, lineType=cv2.LINE_8)
        for q in p:  # round joins and caps, as a pen would draw them
            cv2.circle(out, tuple(int(v) for v in q), max(1, width // 2), 1, -1)
    return out.astype(bool)


def polygon_mask(shape: tuple[int, int], polygons) -> np.ndarray:
    out = np.zeros(shape, np.uint8)
    for poly in polygons or []:
        q = np.round(np.asarray(poly, np.float64)).astype(np.int32).reshape(-1, 2)
        if len(q) >= 3:
            cv2.fillPoly(out, [q], 1)
    return out.astype(bool)


# ---------------------------------------------------------------- skeleton graph
_NEIGHBOURS = np.ones((3, 3), np.uint8)


def _degree(skel: np.ndarray) -> np.ndarray:
    return (cv2.filter2D(skel.astype(np.uint8), -1, _NEIGHBOURS, borderType=cv2.BORDER_CONSTANT) - skel.astype(np.uint8)) * skel


def skeleton(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """-> (Zhang skeleton, medial-axis distance map) of one axial mask. The distance is in pixels (half width)."""
    from skimage.morphology import medial_axis, skeletonize

    mask = np.asarray(mask, bool)
    skel = skeletonize(mask, method="zhang")
    _, distance = medial_axis(mask, return_distance=True)
    return skel, distance


def _local_radius(distance: np.ndarray, rc: np.ndarray, window: int = 2) -> np.ndarray:
    """Medial-axis distance near skeleton pixels (max in a small window: the Zhang and medial-axis lines differ by a pixel)."""
    h, w = distance.shape
    out = np.empty(len(rc))
    for i, (r, c) in enumerate(rc):
        out[i] = distance[max(0, r - window):min(h, r + window + 1), max(0, c - window):min(w, c + window + 1)].max()
    return out


def graph(skel: np.ndarray, distance: np.ndarray, origin_xy=(0, 0)) -> dict:
    """The graph of one skeleton. origin_xy is added to every returned point (array -> item or photo pixels).

    -> {"endpoints": [{"node", "xy"}], "junction_regions": [{"node", "xy" (centroid), "pixels"}],
        "paths": [{"path_id", "src", "dst", "coords" [[x, y], ...], "length_px", "width_px" {med, min, max},
                   "direction_deg" {start, end} (atan2 of dy, dx; x right, y down), "kind"}], "skeleton_px"}
    A path's src / dst is an endpoint node `e<i>`, a junction region `j<i>`, or `loop` for a closed loop."""
    import skan

    skel = np.asarray(skel, bool)
    ox, oy = origin_xy
    out = {"endpoints": [], "junction_regions": [], "paths": [], "skeleton_px": int(skel.sum())}
    if out["skeleton_px"] == 0:
        return out
    degree = _degree(skel)
    junction = skel & (degree >= 3)
    n_j, labels = cv2.connectedComponents(junction.astype(np.uint8), connectivity=8)   # neighbouring junction pixels = one region
    for j in range(1, n_j):
        rr, cc = np.nonzero(labels == j)
        out["junction_regions"].append({"node": f"j{j - 1}", "xy": [float(cc.mean() + ox), float(rr.mean() + oy)], "pixels": int(len(rr))})
    ends = np.argwhere(skel & (degree == 1))
    end_index = {(int(r), int(c)): i for i, (r, c) in enumerate(ends)}
    for i, (r, c) in enumerate(ends):
        out["endpoints"].append({"node": f"e{i}", "xy": [float(c + ox), float(r + oy)]})
    single = skel & (degree == 0)                     # an isolated pixel: one endpoint, no path
    for r, c in np.argwhere(single):
        out["endpoints"].append({"node": f"e{len(out['endpoints'])}", "xy": [float(c + ox), float(r + oy)]})

    def node_of(r, c):
        if (r, c) in end_index:
            return f"e{end_index[(r, c)]}"
        lab = labels[r, c]
        if lab:
            return f"j{lab - 1}"
        window = labels[max(0, r - 1):r + 2, max(0, c - 1):c + 2]    # skan may stop one pixel next to a junction region
        found = window[window > 0]
        return f"j{found[0] - 1}" if len(found) else "loop"

    data = skan.Skeleton(skel.astype(np.uint8))
    for p in range(data.n_paths):
        rc = np.asarray(data.path_coordinates(p)).astype(int)
        if len(rc) == 0:
            continue
        src, dst = node_of(*rc[0]), node_of(*rc[-1])
        xy = np.stack([rc[:, 1] + ox, rc[:, 0] + oy], axis=1).astype(float)
        steps = np.hypot(*np.diff(rc, axis=0).T) if len(rc) > 1 else np.zeros(0)
        radius = _local_radius(distance, rc)
        k = min(len(rc) - 1, 5)
        direction = lambda a, b: float(np.degrees(np.arctan2(b[0] - a[0], b[1] - a[1])))   # rc order: (dy, dx)
        kinds = {("e", "e"): "endpoint_endpoint", ("e", "j"): "junction_endpoint", ("j", "e"): "junction_endpoint", ("j", "j"): "junction_junction"}
        out["paths"].append({"path_id": f"p{p}", "src": src, "dst": dst, "coords": xy.round(1).tolist(), "length_px": float(steps.sum()),
                             "width_px": {"med": float(2 * np.median(radius)), "min": float(2 * radius.min()), "max": float(2 * radius.max())},
                             "direction_deg": {"start": direction(rc[0], rc[k]) if k else None, "end": direction(rc[-1 - k], rc[-1]) if k else None},
                             "kind": kinds.get((src[0], dst[0]), "loop")})
    return out


def prune(g: dict, distance: np.ndarray, keypoints_xy, cfg: dict, origin_xy=(0, 0)) -> tuple[dict, list[dict]]:
    """Terminal branches (junction - endpoint) that do not stick out of the parent and have no keypoint at their end.

    For each terminal branch: r_j = medial-axis distance at its junction end, protrusion = length - r_j. It is pruned
    only when protrusion < cfg["spur_ratio"] x r_j AND no keypoint lies within max(r_j, cfg["support_min_px"]) of the
    endpoint. -> (pruned graph, [{"path_id", "length_px", "junction_radius_px", "protrusion_px", "keypoint_support", "pruned"}])."""
    ox, oy = origin_xy
    kp = np.asarray(keypoints_xy, float).reshape(-1, 2) if len(keypoints_xy) else np.zeros((0, 2))
    decisions, drop = [], set()
    for path in g["paths"]:
        if path["kind"] != "junction_endpoint":
            continue
        coords = np.asarray(path["coords"])
        j_end, e_end = (coords[0], coords[-1]) if path["src"].startswith("j") else (coords[-1], coords[0])
        r, c = int(round(j_end[1] - oy)), int(round(j_end[0] - ox))
        r_j = float(distance[max(0, r - 2):r + 3, max(0, c - 2):c + 3].max())
        protrusion = path["length_px"] - r_j
        reach = max(r_j, float(cfg["support_min_px"]))
        supported = bool(len(kp) and np.hypot(*(kp - e_end).T).min() <= reach)
        pruned = protrusion < cfg["spur_ratio"] * r_j and not supported
        decisions.append({"path_id": path["path_id"], "length_px": path["length_px"], "junction_radius_px": r_j, "protrusion_px": protrusion,
                          "keypoint_support": supported, "pruned": pruned})
        if pruned:
            drop.add(path["path_id"])
    kept = [p for p in g["paths"] if p["path_id"] not in drop]
    used = {p["src"] for p in kept} | {p["dst"] for p in kept}
    pruned_g = {**g, "paths": kept, "endpoints": [e for e in g["endpoints"] if e["node"] in used or not g["paths"]],
                "junction_regions": [j for j in g["junction_regions"] if j["node"] in used]}
    return pruned_g, decisions


def axial_record(mask: np.ndarray, frame: Frame, keypoints_photo_xy, exclusion: np.ndarray | None, cfg: dict, pad: int = 3) -> dict:
    """Skeleton, raw and pruned graph of ONE axial mask (item pixels), all points returned in photo pixels.

    The mask is cut to its bounding box (+pad) first, so the arrays stay small; the cut is undone in the points."""
    mask = np.asarray(mask, bool)
    if not mask.any():
        return {"mask_area_px": 0, "skeleton_raw": None, "skeleton_pruned": None, "pruning": [], "excluded_skeleton_px": 0}
    rows, cols = np.nonzero(mask)
    r0, c0 = max(0, rows.min() - pad), max(0, cols.min() - pad)
    r1, c1 = min(mask.shape[0], rows.max() + pad + 1), min(mask.shape[1], cols.max() + pad + 1)
    cut = mask[r0:r1, c0:c1]
    skel, distance = skeleton(cut)
    excluded = 0
    if exclusion is not None:
        inside = skel & exclusion[r0:r1, c0:c1]
        excluded = int(inside.sum())
        skel = skel & ~inside
    if frame.scale != 1.0:
        raise ValueError("axial_record expects item pixels at the photo scale (scale 1); resize masks before")
    origin = (c0 + frame.x0, r0 + frame.y0)
    raw = graph(skel, distance, origin)
    pruned, decisions = prune(raw, distance, keypoints_photo_xy, cfg["prune"], origin)
    return {"mask_area_px": int(mask.sum()), "skeleton_raw": raw, "skeleton_pruned": pruned, "pruning": decisions, "excluded_skeleton_px": excluded,
            "width_note": "image-plane width in pixels (2 x medial-axis distance); not a physical diameter"}


# ---------------------------------------------------------------- blade base / tip candidates
def blade_candidates(blade_mask: np.ndarray, frame: Frame, axial_ends_photo_xy, human: dict, cfg: dict) -> dict:
    """Base and tip of one leaf blade. Owner points win (provenance `human`); otherwise geometric candidates:
    base = the blade contour point nearest to an axial end, if that end is within cfg["base_max_gap_share"] x the
    blade's equivalent diameter; tip = the contour point farthest from that base. The tip candidate is NOT a confirmed
    tip, and nothing here is a midrib."""
    out = {"base": None, "tip": None}
    for key in ("base", "tip"):
        if human.get(key) is not None:
            out[key] = {"xy": [float(v) for v in human[key]], "provenance": PROV_HUMAN}
    blade_mask = np.asarray(blade_mask, bool)
    if not blade_mask.any():
        return out
    contours, _ = cv2.findContours(blade_mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    contour = frame.to_photo(np.vstack([c.reshape(-1, 2) for c in contours]).astype(float))
    diameter = 2 * np.sqrt(blade_mask.sum() / np.pi) / frame.scale
    base = out["base"]["xy"] if out["base"] else None
    if base is None and len(axial_ends_photo_xy):
        ends = np.asarray(axial_ends_photo_xy, float).reshape(-1, 2)
        gaps = np.hypot(contour[:, None, 0] - ends[None, :, 0], contour[:, None, 1] - ends[None, :, 1])
        i, j = np.unravel_index(np.argmin(gaps), gaps.shape)
        if gaps[i, j] <= cfg["base_max_gap_share"] * diameter:
            base = contour[i].tolist()
            out["base"] = {"xy": base, "provenance": PROV_GEOMETRIC, "gap_to_axial_end_px": float(gaps[i, j]), "rule": "contour point nearest an axial end"}
    if out["tip"] is None and base is not None:
        far = int(np.argmax(np.hypot(*(contour - base).T)))
        out["tip"] = {"xy": contour[far].tolist(), "provenance": PROV_GEOMETRIC, "rule": "contour point farthest from the base (not a confirmed tip)"}
        item_xy = frame.to_item([contour[far]])[0]
        h, w = blade_mask.shape
        if item_xy[0] <= 1 or item_xy[1] <= 1 or item_xy[0] >= w - 2 or item_xy[1] >= h - 2:
            out["tip"]["flags"] = ["on_crop_border"]   # the blade is cut by the crop: the real tip is outside
    return out
