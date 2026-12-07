"""Alocasia organs, phase G3 (decision C39): attachment hypotheses, front-back values, lean data, export, check page.

  python -m phone_analysis.organ_attach run     # per item: attachments, overlaps, lean data, instance map (cached by input hash)
  python -m phone_analysis.organ_attach page    # the check page (outside OneDrive); the owner answers questions there
  python -m phone_analysis.organ_attach score   # hypotheses against the owner's check answers (numbers only)

Inputs: the owner's G1 lines and points (the owner chose the drawn lines over the accepted SAM skeletons), the G1 graphs
(blade base / tip geometric candidates), the leaf-mask proposals, and the G2 depth maps. Schema: blade -> petiole ->
plant_base. Nothing here is trained: every attachment is a hypothesis with its evidence components; the evidence score
is heuristic, not a probability. Connectivity and occlusion order are separate records ("in front of" is not
"connected to"). A path across a gap is `inferred` and never edits a mask. x, y and relative depth are not a 3D
coordinate system. Every number is image-plane, single view, camera tilt unknown.
"""

import hashlib
import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from phone_analysis import common, occlusion, organ_depth, organ_graph, organs
from phone_analysis.providers import depth as backends

TOOL_VERSION = "phone_analysis.organ_attach 1.0"
CHECK_PAGE = common.REPO_ROOT / "phone_analysis" / "organ_check_page.html"
CHECK_TASK = "alocasia_organs_check"
FRAME_NOTE = "x, y = pixels of the orientation-applied original photo; depth = relative inverse depth (larger = nearer, no unit). x, y and depth together are NOT a 3D coordinate system."
LEAN_NOTE = "image-plane, single view, camera tilt unknown"


def _cfg() -> tuple[dict, dict]:
    cfg = organs.load()
    if "attach" not in cfg:
        raise SystemExit("config/organs.json has no `attach` block")
    return cfg, cfg["attach"]


def out_dir(ac: dict) -> Path:
    return common.REPO_ROOT / "runs" / ac["run_id"]


def params_sha256(ac: dict) -> str:
    return hashlib.sha256(json.dumps([TOOL_VERSION, organs._clean(ac)], sort_keys=True).encode()).hexdigest()


def declare(ac: dict) -> None:
    contract = out_dir(ac) / "CONTRACT.md"
    sha = params_sha256(ac)
    if not contract.exists():
        organs.write_new(contract, f"""# CONTRACT — {ac['run_id']} (organs G3: attachments, front-back values, lean data, check page)

Written before any item was computed. Prompt CLI_PROMPT_HOMEFARM_C_SINGLE_IMAGE_ORGAN_SKELETON_ATTACHMENT_DEPTH_ALOCASIA_2026-11-29
section 6; decision C39. params_sha256: {sha}. Tool: {TOOL_VERSION}.
Lines: the owner's drawn lines (owner 2026-11-29). Evidence scores are heuristic, not probabilities; depth is recorded but
weighs 0 until the owner's front-back answers validate it; front-back is reported as values with status unresolved.
Not available: a minimum-cost path on an organ-probability map (no trained axial model; G4).
{FRAME_NOTE}

{json.dumps(organs._clean(ac), ensure_ascii=False, indent=1)}
""", text=True)
    elif f"params_sha256: {sha}" not in contract.read_text(encoding="utf-8"):
        raise SystemExit(f"{contract} declares other parameters; a change is a new run_id")


# ---------------------------------------------------------------- geometry
def angle_deg(u, v) -> float:
    nu, nv = np.hypot(*u), np.hypot(*v)
    if nu == 0 or nv == 0:
        return float("nan")
    return float(np.degrees(np.arccos(np.clip(np.dot(u, v) / (nu * nv), -1, 1))))


def tangent_component(direction, target_vector) -> float | None:
    a = angle_deg(direction, target_vector)
    return None if math.isnan(a) else float((1 + math.cos(math.radians(a))) / 2)


def polygon_gap(point, polygons) -> tuple[float, np.ndarray]:
    """Distance from a point to the nearest polygon (0 inside) and the nearest boundary point (the point itself if inside)."""
    best, near = float("inf"), np.asarray(point, float)
    for poly in polygons:
        q = np.asarray(poly, np.float32).reshape(-1, 2)
        if len(q) < 3:
            continue
        signed = cv2.pointPolygonTest(q.reshape(-1, 1, 2), (float(point[0]), float(point[1])), True)
        if signed >= 0:
            return 0.0, np.asarray(point, float)
        ring = occlusion.resample(np.vstack([q, q[:1]]), 1.0)
        d = np.hypot(*(ring - np.asarray(point, float)).T)
        k = int(d.argmin())
        if d[k] < best:
            best, near = float(d[k]), ring[k]
    return best, near


def polygon_centroid(polygons) -> np.ndarray | None:
    area, cx, cy = 0.0, 0.0, 0.0
    for poly in polygons:
        m = cv2.moments(np.asarray(poly, np.float32).reshape(-1, 1, 2))
        if m["m00"] > 0:
            area, cx, cy = area + m["m00"], cx + m["m10"], cy + m["m01"]
    return np.array([cx / area, cy / area]) if area > 0 else None


def window(ac: dict, width: float) -> float:
    return max(ac["tangent_window_widths"] * width, ac["tangent_window_min_px"])


def lean(line: np.ndarray, width: float, ac: dict, base_xy) -> dict:
    """Image-plane lean data of one owner line (drawn base -> blade). Angle from the image vertical: 0 = up, + = towards +x."""
    win = window(ac, width)
    length = occlusion.arc_length(line)
    out = {"length_px": length, "width_px": width, "note": LEAN_NOTE, "angle_from_vertical_deg": {}}
    for share in ac["lean_positions"]:
        k = int(round(share * (len(line) - 1)))
        lo, hi = max(0, k - int(win / 2)), min(len(line) - 1, k + int(win / 2))
        if share == 0:
            lo, hi = 0, min(len(line) - 1, int(win))
        if share == 1:
            lo, hi = max(0, len(line) - 1 - int(win)), len(line) - 1
        v = line[hi] - line[lo]
        out["angle_from_vertical_deg"][str(share)] = float(np.degrees(np.arctan2(v[0], -v[1]))) if np.hypot(*v) else None
    step = max(1, int(round(win)))
    pts = line[::step] if len(line) > 2 * step else line[[0, -1]]
    turns = []
    for a, b, c in zip(pts, pts[1:], pts[2:]):
        turn = angle_deg(b - a, c - b)
        if not math.isnan(turn):
            turns.append(turn)
    out["curvature"] = {"total_turning_deg": float(sum(turns)), "turning_deg_per_100px": float(sum(turns) / length * 100) if length else None,
                        "sample_step_px": step}
    anchor = np.asarray(base_xy, float) if base_xy is not None else line[0]
    d = -occlusion.end_direction(line, False, win)       # direction leaving the base end, into the line
    p = line[-1] - anchor
    if np.hypot(*d):
        perp = p - np.dot(p, d) * d
        sag = float(np.hypot(*perp)) * (1 if perp[1] >= 0 else -1)
        out["sag"] = {"px": sag, "over_length": sag / length if length else None, "anchor": "plant_base" if base_xy is not None else "line_start",
                      "definition": "offset of the blade end from the straight line that leaves the anchor along the line's start direction; + = lower in the image"}
    return out


# ---------------------------------------------------------------- local masks (bbox-limited, crop pixels)
def line_box(points, width, shape):
    p = np.asarray(points, float)
    r = int(math.ceil(width / 2)) + 2
    x0, y0 = max(0, int(p[:, 0].min()) - r), max(0, int(p[:, 1].min()) - r)
    x1, y1 = min(shape[1], int(p[:, 0].max()) + r + 1), min(shape[0], int(p[:, 1].max()) + r + 1)
    return x0, y0, organ_graph.line_mask((y1 - y0, x1 - x0), p - [x0, y0], width)


def poly_box(polygons, shape):
    q = np.concatenate([np.asarray(p, float).reshape(-1, 2) for p in polygons])
    x0, y0 = max(0, int(q[:, 0].min())), max(0, int(q[:, 1].min()))
    x1, y1 = min(shape[1], int(q[:, 0].max()) + 2), min(shape[0], int(q[:, 1].max()) + 2)
    return x0, y0, organ_graph.polygon_mask((y1 - y0, x1 - x0), [np.asarray(p, float) - [x0, y0] for p in polygons])


def _window(box, x0, y0, x1, y1):
    bx, by, m = box
    out = np.zeros((y1 - y0, x1 - x0), bool)
    sx0, sy0, sx1, sy1 = max(x0, bx), max(y0, by), min(x1, bx + m.shape[1]), min(y1, by + m.shape[0])
    if sx1 > sx0 and sy1 > sy0:
        out[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = m[sy0 - by:sy1 - by, sx0 - bx:sx1 - bx]
    return out


def depth_stats(native, photo_wh, origin, mask) -> dict:
    cells = organ_depth.native_cells(mask, origin, photo_wh, native.shape)
    return {"native_cells": int(len(cells)), **organ_depth.robust(native.ravel()[cells])}


def overlaps(organs_list, shape, native, photo_wh, crop, fb, spread) -> list[dict]:
    """Every pair of organ masks overlapping >= min_overlap_px: depth medians in the overlap and in each organ's ring."""
    out = []
    for i in range(len(organs_list)):
        for j in range(i + 1, len(organs_list)):
            a, b = organs_list[i], organs_list[j]
            ax, ay, am = a["box"]
            bx, by, bm = b["box"]
            x0, y0, x1, y1 = max(ax, bx), max(ay, by), min(ax + am.shape[1], bx + bm.shape[1]), min(ay + am.shape[0], by + bm.shape[0])
            if x1 <= x0 or y1 <= y0:
                continue
            both = _window(a["box"], x0, y0, x1, y1) & _window(b["box"], x0, y0, x1, y1)
            n = int(both.sum())
            if n < fb["min_overlap_px"]:
                continue
            widths = [o["width_px"] for o in (a, b) if o.get("width_px")]
            r = int(max(fb["ring_widths"] * (min(widths) if widths else 0), fb["ring_min_px"]))
            X0, Y0 = max(0, x0 - r), max(0, y0 - r)
            X1, Y1 = min(shape[1], x1 + r), min(shape[0], y1 + r)
            ov = np.zeros((Y1 - Y0, X1 - X0), bool)
            ov[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0] = both
            ring = cv2.dilate(ov.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))).astype(bool) & ~ov
            origin = (crop[0] + X0, crop[1] + Y0)
            near_a = depth_stats(native, photo_wh, origin, ring & _window(a["box"], X0, Y0, X1, Y1) & ~_window(b["box"], X0, Y0, X1, Y1))
            near_b = depth_stats(native, photo_wh, origin, ring & _window(b["box"], X0, Y0, X1, Y1) & ~_window(a["box"], X0, Y0, X1, Y1))
            inside = depth_stats(native, photo_wh, origin, ov)
            ys, xs = np.nonzero(both)
            rec = {"pair_id": f"{a['id']}|{b['id']}", "a": a["id"], "b": b["id"], "kinds": [a["kind"], b["kind"]], "overlap_px": n,
                   "overlap_centre_xy": [float(xs.mean() + x0 + crop[0]), float(ys.mean() + y0 + crop[1])], "ring_px": r,
                   "depth_overlap": inside, "depth_near_a": near_a, "depth_near_b": near_b, "status": "unresolved",
                   "note": "occlusion order only (not connectivity); no validated threshold, so no verdict"}
            if near_a.get("n") and near_b.get("n") and inside.get("n"):
                rec["values"] = {"a_minus_b_over_spread": (near_a["median"] - near_b["median"]) / spread if spread else None,
                                 "nearer_by_depth": a["id"] if near_a["median"] > near_b["median"] else b["id"],
                                 "overlap_depth_closer_to": a["id"] if abs(inside["median"] - near_a["median"]) < abs(inside["median"] - near_b["median"]) else b["id"]}
            if "line" in rec["kinds"]:
                rec["owner_line_drawn_through_overlap"] = [o["id"] for o in (a, b) if o["kind"] == "line"]
            out.append(rec)
    return out


# ---------------------------------------------------------------- attachments
def _score(components: dict) -> float:
    vals = [v for k, v in components.items() if k in ("distance", "tangent", "keypoint") and v is not None]
    return float(np.mean(vals)) if vals else 0.0


def decide(cands: list[dict], touch_px: float, tie_share: float) -> dict:
    """Status of one end: visible_evidence / inferred / unresolved, never forced."""
    if not cands:
        return {"status": "unresolved", "outcome": "no_supported_attachment"}
    cands.sort(key=lambda c: -c["evidence_score"])
    best = cands[0]
    if len(cands) > 1 and cands[1]["evidence_score"] >= tie_share * best["evidence_score"]:
        return {"status": "unresolved", "outcome": "competing_candidates", "leading": best["target"]}
    return {"status": "visible_evidence" if best["gap_px"] <= touch_px else "inferred", "outcome": "candidate", "target": best["target"]}


def blade_end(line, width, leaves, owner_points, native_val, leaf_depth, spread, ac) -> dict:
    """The blade-side end of an owner line against every leaf mask of the item."""
    bc = ac["blade"]
    end, out_dir_ = line[-1], occlusion.end_direction(line, True, window(ac, width))
    # owner blade-base points near this end: the keypoint component then exists for every candidate (1 = its leaf, 0 = other leaves)
    near_pts = [p for p in owner_points if p["kind"] == "blade_base" and np.hypot(*(np.asarray(p["xy"], float) - end)) <= bc["keypoint_support_widths"] * width]
    cands = []
    for leaf in leaves:
        gap, near = polygon_gap(end, leaf["polygons"])
        if gap > bc["max_gap_widths"] * width:
            continue
        target_vec = (near - end) if gap > 0 else (leaf["centroid"] - end if leaf["centroid"] is not None else np.zeros(2))
        comp = {"gap_px": gap, "distance": float(math.exp(-gap / (bc["distance_scale_widths"] * width))),
                "tangent": tangent_component(out_dir_, target_vec), "keypoint": None, "depth_diff_over_spread": None,
                "depth_weight": 0}
        if near_pts:
            comp["keypoint"] = 1.0 if any(p.get("leaf_id") == leaf["leaf_id"] for p in near_pts) else 0.0
        if native_val is not None and leaf_depth.get(leaf["leaf_id"], {}).get("n"):
            comp["depth_diff_over_spread"] = (native_val - leaf_depth[leaf["leaf_id"]]["median"]) / spread if spread else None
        path = None if gap == 0 else [end.tolist(), near.tolist()]
        cands.append({"target": leaf["leaf_id"], "gap_px": gap, "components": comp, "evidence_score": _score(comp),
                      "hypothesis_path": path, "path_status": None if path is None else "inferred"})
    return {"end_xy": end.tolist(), "candidates": cands, **decide(cands, bc["touch_widths"] * width, ac["tie_share"])}


def base_end(line, width, base, ac) -> dict:
    bc = ac["base"]
    start = line[0]
    if base is None:
        return {"end_xy": start.tolist(), "candidates": [], "status": "unresolved", "outcome": "no_plant_base_point"}
    out_dir_ = occlusion.end_direction(line, False, window(ac, width))
    gap = float(np.hypot(*(np.asarray(base["xy"], float) - start)))
    limit = max(bc["max_gap_widths"] * width, bc["max_gap_line_share"] * occlusion.arc_length(line))
    if gap > limit:
        return {"end_xy": start.tolist(), "candidates": [], "status": "unresolved", "outcome": "no_supported_attachment", "gap_px": gap, "max_gap_px": limit}
    comp = {"gap_px": gap, "distance": float(math.exp(-gap / limit)), "tangent": tangent_component(out_dir_, np.asarray(base["xy"], float) - start),
            "keypoint": 1.0, "base_visibility": base["visibility"], "depth_weight": 0}
    touch = gap <= bc["touch_widths"] * width and base["visibility"] == "visible"
    cand = {"target": "plant_base", "gap_px": gap, "components": comp, "evidence_score": _score(comp),
            "hypothesis_path": None if touch else [start.tolist(), list(map(float, base["xy"]))], "path_status": None if touch else "inferred"}
    return {"end_xy": start.tolist(), "candidates": [cand], "status": "visible_evidence" if touch else "inferred", "outcome": "candidate",
            "target": "plant_base", "max_gap_px": limit}


def continuations(lines: list[dict], ac: dict) -> list[dict]:
    """Hidden-stretch hypotheses: blade end of piece A -> base end of piece B (owner groups are recorded as such)."""
    cc, out = ac["continuation"], []
    for a in lines:
        for b in lines:
            if a is b:
                continue
            wa, wb = a["width_px"], b["width_px"]
            gap = float(np.hypot(*(b["line"][0] - a["line"][-1])))
            owner_same = bool(a.get("group") and a.get("group") == b.get("group") and (b.get("group_order") or 0) == (a.get("group_order") or 0) + 1)
            ta = occlusion.end_direction(a["line"], True, window(ac, wa))
            tb = -occlusion.end_direction(b["line"], False, window(ac, wb))      # direction entering B
            turn = angle_deg(ta, tb)
            ratio = max(wa, wb) / max(min(wa, wb), 1e-9)
            if not owner_same and (gap > cc["max_gap_widths"] * (wa + wb) / 2 or math.isnan(turn) or turn > cc["max_angle_deg"] or ratio > cc["max_width_ratio"]):
                continue
            comp = {"gap_px": gap, "distance": float(math.exp(-gap / (cc["distance_scale_widths"] * (wa + wb) / 2))),
                    "tangent": float((1 + math.cos(math.radians(turn))) / 2) if not math.isnan(turn) else None, "turn_deg": turn,
                    "width_ratio": ratio, "owner_same_petiole": owner_same, "depth_weight": 0}
            path = occlusion.predict("hermite", a["line"], b["line"], window(ac, (wa + wb) / 2))
            out.append({"from": a["axial_id"], "to": b["axial_id"], "components": comp, "evidence_score": _score(comp),
                        "status": "inferred", "provenance": "human (owner group) + hermite path" if owner_same else "geometric hypothesis (hermite path)",
                        "hypothesis_path": path[:: max(1, len(path) // 60)].round(1).tolist() + [path[-1].round(1).tolist()]})
    return out


# ---------------------------------------------------------------- one item
def latest_graph(cfg: dict, item_id: str, saved_at: str) -> dict:
    found = [organs._json(p) for p in (organs.run_dir(cfg) / "graphs" / item_id).glob("*.json")]
    found = [g for g in found if g.get("answer_saved_at") == saved_at]
    if not found:
        raise SystemExit(f"{item_id}: no G1 graph for the current answer; run `python -m phone_analysis.organs graph`")
    return found[0]


def item_hash(answer: dict, depth_sha: str, leaves: list, ac: dict) -> str:
    return hashlib.sha256(json.dumps([TOOL_VERSION, params_sha256(ac), answer, depth_sha, [l["leaf_id"] for l in leaves]], sort_keys=True).encode()).hexdigest()


def compute_item(cfg, ac, item, answer, depth_rec, native, leaves_crop) -> dict:
    crop = item["crop"] if item["kind"] == "canopy" else [0, 0, *depth_rec["input"]["photo_wh"]]
    origin = np.asarray(crop[:2], float)
    shape = (crop[3] - crop[1], crop[2] - crop[0])
    photo_wh = depth_rec["input"]["photo_wh"]
    spread = float(np.percentile(native, 95) - np.percentile(native, 5))
    leaves = [{"leaf_id": p["leaf_id"], "polygons": [np.asarray(q, float) + origin for q in p["polygons"]],
               "centroid": polygon_centroid([np.asarray(q, float) + origin for q in p["polygons"]])} for p in leaves_crop]
    organs_list, leaf_depth = [], {}
    for p in leaves_crop:
        box = poly_box(p["polygons"], shape)
        organs_list.append({"id": p["leaf_id"], "kind": "leaf", "box": box, "width_px": None})
    lines = []
    for a in answer.get("axial", []):
        if len(a["points"]) < 2:
            continue
        line = occlusion.resample(np.asarray(a["points"], float) + origin)
        lines.append({"axial_id": a["axial_id"], "organ": a["organ"], "width_px": a["width_px"], "line": line,
                      "group": a.get("group_id"), "group_order": a.get("group_order"), "blade_leaf_id": a.get("blade_leaf_id")})
        organs_list.append({"id": a["axial_id"], "kind": "line", "box": line_box(a["points"], a["width_px"], shape), "width_px": a["width_px"]})
    for o in organs_list:
        if o["kind"] == "leaf":
            others = [q for q in organs_list if q["kind"] == "line"]
            x0, y0, m = o["box"]
            free = m.copy()
            for q in others:
                free &= ~_window(q["box"], x0, y0, x0 + m.shape[1], y0 + m.shape[0])
            leaf_depth[o["id"]] = depth_stats(native, photo_wh, (crop[0] + x0, crop[1] + y0), free)
    base = None
    if answer.get("plant_base"):
        base = {"xy": (np.asarray(answer["plant_base"]["xy"], float) + origin).tolist(), "visibility": answer["plant_base"]["visibility"]}
    owner_points = [{**p, "xy": (np.asarray(p["xy"], float) + origin).tolist()} for p in answer.get("blade_points", [])]
    records = []
    for l in lines:
        end_val = float(backends.bilinear(native, backends.photo_to_native([l["line"][-1]], photo_wh, native.shape))[0])
        blade = blade_end(l["line"], l["width_px"], leaves, owner_points, end_val, leaf_depth, spread, ac)
        if l["blade_leaf_id"]:
            blade.update({"status": "visible_evidence", "outcome": "owner_link", "target": l["blade_leaf_id"], "provenance": "human"})
        line_depth = organ_depth.robust(backends.bilinear(native, backends.photo_to_native(l["line"], photo_wh, native.shape)))
        records.append({"node_id": l["axial_id"], "organ": l["organ"], "provenance": "human", "visible_geometry": {
                            "centreline_photo_xy": l["line"][:: max(1, len(l["line"]) // 200)].round(1).tolist() + [l["line"][-1].round(1).tolist()],
                            "width_px": l["width_px"], "drawn_order": "base_to_blade (owner instruction)"},
                        "parent_candidates": {"base_end": base_end(l["line"], l["width_px"], base, ac), "blade_end": blade},
                        "local_depth": {"along_line_unmasked": line_depth, "blade_end_value": end_val, "status": organ_depth.STATUS,
                                        "note": "for G2's masked samples see runs/261129_organ_depth_v1/samples_*.json"},
                        "lean": lean(l["line"], l["width_px"], ac, base["xy"] if base else None),
                        "owner_group": l["group"], "owner_group_order": l["group_order"]})
    plant = {"note": LEAN_NOTE}
    if records:
        angles = [r["lean"]["angle_from_vertical_deg"].get("0") for r in records if r["organ"] == "petiole"]
        angles = [a for a in angles if a is not None]
        if angles:
            plant["petiole_base_angle_deg"] = {"min": min(angles), "max": max(angles), "spread": max(angles) - min(angles), "n": len(angles)}
        pts = np.concatenate([l["line"] for l in lines] + [np.concatenate(l["polygons"]) for l in leaves]) if leaves else np.concatenate([l["line"] for l in lines])
        size = float(np.hypot(*(pts.max(0) - pts.min(0))))
        cents = [l["centroid"] for l in leaves if l["centroid"] is not None]
        if base and cents and size:
            off = (np.mean(cents, axis=0) - np.asarray(base["xy"])) / size
            plant["blade_centroid_offset_from_base_over_plant_size"] = {"dx": float(off[0]), "dy": float(off[1]), "plant_size_px": size,
                                                                       "plant_size": "diagonal of the box around the owner lines and the item's leaf masks"}
    fb = overlaps(organs_list, shape, native, photo_wh, crop, ac["front_back"], spread)
    return {"records": records, "continuations": continuations(lines, ac), "front_back": fb, "plant": plant,
            "leaves": [{"leaf_id": l["leaf_id"], "provenance": "proposal:leaf_instances_v2 (SAM 2.1 base+, untuned)",
                        "centroid_xy": None if l["centroid"] is None else l["centroid"].tolist(), "depth": leaf_depth.get(l["leaf_id"])} for l in leaves],
            "plant_base": base, "spread_p5_p95": spread, "crop": crop, "organs_for_map": organs_list}


def instance_map(path: Path, shape, organs_list) -> dict:
    """uint16 PNG in crop pixels: 0 = none, leaves 1.., owner line bands 1001.. drawn last (the owner marked them visible)."""
    if path.exists():
        return {"path": path.as_posix()}
    path.parent.mkdir(parents=True, exist_ok=True)
    m = np.zeros(shape, np.uint16)
    ids, n_leaf, n_line = {}, 0, 0
    for kind in ("leaf", "line"):
        for o in organs_list:
            if o["kind"] != kind:
                continue
            if kind == "leaf":
                n_leaf += 1
                v = n_leaf
            else:
                n_line += 1
                v = 1000 + n_line
            x0, y0, mk = o["box"]
            region = m[y0:y0 + mk.shape[0], x0:x0 + mk.shape[1]]
            region[mk[:region.shape[0], :region.shape[1]]] = v
            ids[str(v)] = o["id"]
    Image.fromarray(m).save(path)
    return {"path": path.as_posix(), "sha256": organ_depth.sha256_file(path), "ids": ids, "order": "leaves first, owner line bands over them",
            "coordinates": "crop pixels; photo = crop origin + pixel"}


def run() -> dict:
    cfg, ac = _cfg()
    declare(ac)
    dc = cfg["depth"]
    answers = organs.read_answers(cfg)
    made, reused, skipped, cache = 0, 0, [], {}
    for item in organs._sample_items(cfg):
        answer = answers.get(item["item_id"])
        if not answer or answer.get("status") != "labelled" or not answer.get("axial"):
            skipped.append({"item_id": item["item_id"], "reason": "no owner line"})
            continue
        rec_path = organ_depth.out_dir(dc) / "inference" / f"{item['photo_id']}.json"
        depth_rec = organs._json(rec_path)
        parts = organs.leaf_parts(cfg, item, cache)
        key = item_hash(answer, depth_rec["native"]["sha256"], parts, ac)
        target = out_dir(ac) / "items" / item["item_id"] / f"{key[:12]}.json"
        if target.exists():
            reused += 1
            continue
        native = np.load(depth_rec["native"]["path"])
        if organ_depth.sha256_file(Path(depth_rec["native"]["path"])) != depth_rec["native"]["sha256"]:
            raise SystemExit(f"{depth_rec['native']['path']} changed since G2")
        graph = latest_graph(cfg, item["item_id"], answer["saved_at"])
        res = compute_item(cfg, ac, item, answer, depth_rec, native, parts)
        shape = (res["crop"][3] - res["crop"][1], res["crop"][2] - res["crop"][0])
        imap = instance_map(Path(ac["work_dir"]) / "instance_maps" / f"{item['item_id']}__{key[:12]}.png", shape, res.pop("organs_for_map"))
        organs.write_new(target, {
            "schema": "alocasia-organs-g3-1", "run_id": ac["run_id"], "tool": TOOL_VERSION, "params_sha256": params_sha256(ac), "input_sha256": key,
            "item_id": item["item_id"], "photo_id": item["photo_id"], "coordinates": FRAME_NOTE,
            "transform": {"crop": res["crop"], "photo_from_crop": "photo = crop origin + crop pixel", "depth_map_to_photo": depth_rec["map_to_photo"]},
            "sources": {"owner_answer_saved_at": answer["saved_at"], "g1_graph_answer_sha256": graph["answer_sha256"],
                        "depth": {"path": depth_rec["native"]["path"], "sha256": depth_rec["native"]["sha256"], "model": depth_rec["model"],
                                  "provenance": depth_rec["provenance"], "status": organ_depth.STATUS}},
            "statuses": {"visible_evidence": "the end touches the candidate", "inferred": "a gap bridged by a hypothesis path (never in a mask)",
                         "unresolved": "no candidate, competing candidates, or (front-back) no validated threshold"},
            "evidence_score_note": "heuristic mean of components (distance, tangent, owner keypoint when given); depth weight 0; not a probability",
            "not_available": "minimum-cost path on an organ-probability map (no trained axial model; G4)",
            "instance_map": imap, "g1_blade_candidates": graph.get("blades", []), "g1_endpoints": {a["axial_id"]: a["skeleton_pruned"]["endpoints"] for a in graph["axial"]},
            **res})
        made += 1
    return {"items_made": made, "items_reused": reused, "skipped": skipped}


def current_items(cfg, ac) -> dict:
    """{item_id: latest G3 record}."""
    out = {}
    for d in sorted((out_dir(ac) / "items").glob("*")):
        files = sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime)
        if files:
            out[d.name] = organs._json(files[-1])
    return out


# ---------------------------------------------------------------- check page and score
def page() -> dict:
    cfg, ac = _cfg()
    pc = ac["check"]
    page_dir = Path(pc["dir"])
    (page_dir / "depth").mkdir(parents=True, exist_ok=True)
    (common.REPO_ROOT / pc["human_dir"]).mkdir(parents=True, exist_ok=True)
    by_item = {i["item_id"]: i for i in organs._sample_items(cfg)}
    g1_page = Path(cfg["page"]["dir"])
    data = []
    for item_id, rec in current_items(cfg, ac).items():
        item = by_item[item_id]
        image = organs.item_image(cfg, item)
        crop = rec["crop"]
        prev = Path(cfg["depth"]["work_dir"]) / "previews" / f"{item['photo_id']}.png"
        depth_rec = organs._json(organ_depth.out_dir(cfg["depth"]) / "inference" / f"{item['photo_id']}.json")
        data.append({"item_id": item_id, "photo_id": item["photo_id"], "crop": crop, "photo_wh": depth_rec["input"]["photo_wh"], "image": image.resolve().as_uri(),
                     "thumb": (g1_page / "images" / f"{item_id}_thumb.jpg").resolve().as_uri(), "depth_preview": prev.resolve().as_uri(),
                     "input_sha256": rec["input_sha256"], "records": rec["records"], "continuations": rec["continuations"],
                     "front_back": [{k: v for k, v in f.items() if k in ("pair_id", "a", "b", "kinds", "overlap_centre_xy", "values", "status")} for f in rec["front_back"]],
                     "leaves": [{"leaf_id": l["leaf_id"], "polygons": p["polygons"], "centroid_xy": l["centroid_xy"]}
                                for l, p in zip(rec["leaves"], organs.leaf_parts(cfg, item, {}))],
                     "plant_base": rec["plant_base"], "blade_candidates": rec["g1_blade_candidates"]})
    import shutil
    shutil.copyfile(CHECK_PAGE, page_dir / "index.html")
    payload = {"task": CHECK_TASK, "labels_root": pc["labels_root"], "human_dir": pc["human_dir"], "items": data}
    (page_dir / "data.js").write_text("window.CHECK_DATA = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    return {"page": (page_dir / "index.html").as_posix(), "items": len(data),
            "questions": {"blade_end": sum(len(d["records"]) for d in data), "front_back": sum(len(d["front_back"]) for d in data),
                          "continuation": sum(len(d["continuations"]) for d in data)}}


def read_check_answers(ac) -> dict:
    best = {}
    for p in sorted((common.REPO_ROOT / ac["check"]["human_dir"]).glob("*.json")):
        a = organs._json(p)
        if a.get("task") == CHECK_TASK and str(a.get("saved_at", "")) >= str(best.get(a["item_id"], {}).get("saved_at", "")):
            best[a["item_id"]] = a
    return best


def score() -> dict:
    cfg, ac = _cfg()
    items, answers = current_items(cfg, ac), read_check_answers(ac)
    blade = {"answered": 0, "owner_cant_tell": 0, "hyp_unresolved": 0, "resolved": 0, "resolved_correct": 0, "owner_none": 0, "hyp_none_correct": 0}
    fb = {"answered": 0, "owner_cant_tell": 0, "depth_nearer_agrees": 0, "overlap_closer_agrees": 0, "judged": 0}
    cont = {"answered": 0, "owner_yes": 0, "owner_no": 0, "owner_cant_tell": 0}
    stale = []
    for item_id, ans in answers.items():
        rec = items.get(item_id)
        if not rec:
            continue
        if ans.get("input_sha256") != rec["input_sha256"]:
            stale.append(item_id)
        recs = {r["node_id"]: r["parent_candidates"]["blade_end"] for r in rec["records"]}
        for node, v in (ans.get("blade_end") or {}).items():
            if node not in recs:
                continue
            blade["answered"] += 1
            h = recs[node]
            if isinstance(v, dict):          # whole-photo item: the owner clicked the leaf (no leaf mask to compare with yet)
                blade["owner_click"] = blade.get("owner_click", 0) + 1
                continue
            if v == "cant_tell":
                blade["owner_cant_tell"] += 1
                continue
            if v == "none":
                blade["owner_none"] += 1
                blade["hyp_none_correct"] += int(h.get("outcome") == "no_supported_attachment")
                continue
            if h["status"] == "unresolved":
                blade["hyp_unresolved"] += 1
            else:
                blade["resolved"] += 1
                blade["resolved_correct"] += int(h.get("target") == v)
        pairs = {f["pair_id"]: f for f in rec["front_back"]}
        for pid, v in (ans.get("front_back") or {}).items():
            if pid not in pairs:
                continue
            fb["answered"] += 1
            if v == "cant_tell":
                fb["owner_cant_tell"] += 1
                continue
            vals = pairs[pid].get("values")
            if vals:
                fb["judged"] += 1
                fb["depth_nearer_agrees"] += int(vals["nearer_by_depth"] == v)
                fb["overlap_closer_agrees"] += int(vals["overlap_depth_closer_to"] == v)
        for key, v in (ans.get("continuation") or {}).items():
            cont["answered"] += 1
            cont["owner_" + {"yes": "yes", "no": "no"}.get(v, "cant_tell")] += 1
    return {"note": "numbers only; hypotheses are heuristic; small sample", "items_answered": len(answers), "answers_on_older_results": stale,
            "blade_end": blade, "front_back": fb, "continuation": cont}


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser("organ_attach", "Organs G3: attachment hypotheses, front-back values, lean data, check page.")
    parser.add_argument("step", choices=["run", "page", "score"])
    return common.run_cli("organ_attach", parser, lambda args: (common.EXIT_OK, {"step": args.step, **{"run": run, "page": page, "score": score}[args.step]()}), argv)


if __name__ == "__main__":
    raise SystemExit(main())
