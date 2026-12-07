"""One photo in, one JSON out: plants, leaf blades, petioles, attachments, relative depth and front-back order
(decision C39 addendum 2026-11-30, for homefarm D's plant-shelf scan registration, D29).

  from phone_analysis.organ_pipeline import analyze
  result = analyze("path/to/photo.jpg")                    # dict, schema homefarm-c-organ-scan-1

  python -m phone_analysis.organ_pipeline <photo> [--photo-id ph0244] [--out result.json] [--no-leaf-masks]

What runs: our canopy detector (plants) and leaf-box detector (models/registry.json, cv_only), SAM 2.1 base+ masks in
the leaf boxes (public, untuned), Depth Anything V2 Small (relative inverse depth). Petioles need a trained model that
does not exist yet: they come from the owner's G1 answers when this photo has them, otherwise they are reported as
`not_available: needs trained model`. Every value carries a status (visible_evidence / inferred / unresolved /
not_available) and its provenance. x, y are photo pixels (orientation applied); depth is relative, has no unit and is
not comparable between photos; x, y and depth are not a 3D coordinate system. See docs/app_api.md.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

from phone_analysis import common, occlusion, organ_attach, organ_depth, organs, preprocess
from phone_analysis.foliage_draft import leaf_instances
from phone_analysis.providers import depth as backends

NOT_AVAILABLE = "not_available"
NEEDS_MODEL = "needs trained model"
_CACHE: dict = {}


# ---------------------------------------------------------------- providers (real ones are built once and cached)
class Providers:
    """plants(image) / leaves(image) -> boxes; masks(image, boxes) -> polygons per box; depth(rgb) -> (native, meta)."""

    def __init__(self, cfg: dict, leaf_masks: bool = True):
        self.cfg, self.leaf_masks = cfg, leaf_masks

    def _yolo(self, name, conf):
        from phone_analysis.providers.yolo_box import YoloBox
        key = ("yolo", name, conf)
        if key not in _CACHE:
            _CACHE[key] = YoloBox(name, confidence=conf)
        return _CACHE[key]

    def plants(self, image):
        p = self.cfg["pipeline"]["plants"]
        det = self._yolo(p["model"], p["confidence"])
        return det.detect(image)["boxes"], det.info

    def leaves(self, image):
        p = self.cfg["pipeline"]["leaves"]
        det = self._yolo(p["model"], p["confidence"])
        return det.detect(image)["boxes"], det.info

    def masks(self, image, boxes):
        if not self.leaf_masks or not boxes:
            return [None] * len(boxes), None
        if "sam" not in _CACHE:
            from phone_analysis.providers.sam import SamBoxPrompt
            _CACHE["sam"] = SamBoxPrompt(common.load(common.REPO_ROOT / "config" / "config.json"))
        sam = _CACHE["sam"]
        return sam.detect(image, [dict(b, cls="leaf") for b in boxes])["masks"], sam.info

    def depth(self, rgb):
        dc = self.cfg["depth"]
        if "depth" not in _CACHE:
            _CACHE["depth"] = backends.make(dc["model"], dc["threads"])
        backend = _CACHE["depth"]
        native, meta = backend.infer(rgb)
        return native, {**meta, **backend.info, "licence": dc["model"]["licence"]}


# ---------------------------------------------------------------- helpers
def front_back(value_a: float, value_b: float, spread: float, rule: dict) -> dict:
    """The owner's 20 % rule on two relative-depth medians (larger = nearer)."""
    if spread <= 0:
        return {"status": rule["status_otherwise"], "diff_over_spread": None}
    diff = (value_a - value_b) / spread
    out = {"diff_over_spread": float(diff), "rule": f"|diff| >= {rule['min_depth_diff_share']} of the photo's p5-p95 depth spread (owner 2026-11-30, unvalidated)"}
    if abs(diff) >= rule["min_depth_diff_share"]:
        return {**out, "status": rule["status_when_met"], "in_front": "a" if diff > 0 else "b"}
    return {**out, "status": rule["status_otherwise"], "in_front": None}


def region_cells(native, photo_wh, origin, mask) -> np.ndarray:
    return organ_depth.native_cells(mask, origin, photo_wh, native.shape)


def cells_stats(native, cells) -> dict:
    return {"native_cells": int(len(cells)), **organ_depth.robust(native.ravel()[cells])}


def _owner_answers(cfg: dict, photo_id: str | None) -> list[dict]:
    if not photo_id:
        return []
    return [a for a in organs.read_answers(cfg).values() if a.get("photo_id") == photo_id and a.get("status") == "labelled"]


def _box_of(b) -> list[float]:
    return [float(b["x1"]), float(b["y1"]), float(b["x2"]), float(b["y2"])]


# ---------------------------------------------------------------- the entry
def analyze(photo, config: dict | None = None, photo_id: str | None = None, providers: Providers | None = None,
            leaf_masks: bool = True) -> dict:
    """One photo (path) -> one JSON-ready dict (schema homefarm-c-organ-scan-1)."""
    cfg = config or organs.load()
    pc, rule, ac = cfg["pipeline"], cfg["front_back_rule"], cfg["attach"]
    prov = providers or Providers(cfg, leaf_masks)
    started = time.perf_counter()
    path = Path(photo)
    with Image.open(path) as raw:
        raw.load()
        image, colour = preprocess.to_srgb(raw)
    rgb = np.asarray(image)
    h, w = rgb.shape[:2]
    photo_wh = [w, h]
    # depth first: importing transformers after the SAM provider has put its repository on sys.path failed on this PC
    # (importlib.metadata read an unreadable file there), so the depth backend is loaded before SAM
    steps, clock = {}, [time.perf_counter()]

    def tick(name):
        now = time.perf_counter()
        steps[name] = round(now - clock[0], 1)
        clock[0] = now

    tick("read_photo")
    native, depth_meta = prov.depth(rgb)
    tick("depth")

    # plants
    plant_boxes, plant_info = prov.plants(image)
    tick("plants")
    plants = [{"plant_id": f"p{i:02d}", "box_xyxy": _box_of(b), "confidence": b["conf"], "status": "visible_evidence",
               "provenance": f"model:{b['model_name']}@{b['model_version']}"} for i, b in enumerate(sorted(plant_boxes, key=lambda b: b["x1"]), start=1)]
    if not plants:
        plants = [{"plant_id": "p01", "box_xyxy": [0.0, 0.0, float(w), float(h)], "confidence": None, "status": "unresolved",
                   "provenance": "fallback:whole_photo (the plant detector found no box)"}]
    canopies = [{"canopy_id": p["plant_id"], "box": p["box_xyxy"]} for p in plants]

    # leaf blades
    leaf_boxes, leaf_info = prov.leaves(image)
    tick("leaf_boxes")
    polys, mask_info = prov.masks(image, leaf_boxes)
    tick("leaf_masks")
    leaves = []
    for i, (b, poly) in enumerate(zip(leaf_boxes, polys), start=1):
        box = _box_of(b)
        leaves.append({"leaf_id": f"l{i:03d}", "plant_id": leaf_instances.owner_canopy(box, canopies), "box_xyxy": box, "confidence": b["conf"],
                       "polygons": poly, "status": "visible_evidence",
                       "provenance": {"box": f"model:{b['model_name']}@{b['model_version']}",
                                      "mask": None if poly is None else "proposal:sam2.1_base_plus (public, untuned)"},
                       "validation": "model_estimate_unvalidated"})

    # depth per leaf and plant
    spread = float(np.percentile(native, 95) - np.percentile(native, 5))
    leaf_cells = {}
    for leaf in leaves:
        if leaf["polygons"]:
            x0, y0, m = organ_attach.poly_box([np.asarray(q, float) for q in leaf["polygons"]], (h, w))
        else:
            x0, y0 = int(leaf["box_xyxy"][0]), int(leaf["box_xyxy"][1])
            m = np.ones((max(1, int(leaf["box_xyxy"][3]) - y0), max(1, int(leaf["box_xyxy"][2]) - x0)), bool)
        leaf_cells[leaf["leaf_id"]] = region_cells(native, photo_wh, (x0, y0), m)
        leaf["relative_depth"] = {**cells_stats(native, leaf_cells[leaf["leaf_id"]]), "region": "mask" if leaf["polygons"] else "box",
                                  "status": "visible_evidence", "validation": organ_depth.STATUS}
    for p in plants:
        own = [l["leaf_id"] for l in leaves if l["plant_id"] == p["plant_id"]]
        if own:
            cells = np.unique(np.concatenate([leaf_cells[i] for i in own]))
            region = f"union of the plant's {len(own)} leaf regions"
        else:
            x0, y0, x1, y1 = (int(v) for v in p["box_xyxy"])
            cells = region_cells(native, photo_wh, (x0, y0), np.ones((max(1, y1 - y0), max(1, x1 - x0)), bool))
            region = "plant box (no leaf found in it)"
        p["relative_depth"] = {**cells_stats(native, cells), "region": region, "validation": organ_depth.STATUS}
        p["leaf_ids"] = own
    ranked = sorted((p for p in plants if p["relative_depth"].get("median") is not None), key=lambda p: -p["relative_depth"]["median"])
    for rank, p in enumerate(ranked, start=1):
        p["depth_rank_nearest_first"] = rank
    plant_pairs = []
    for i in range(len(plants)):
        for j in range(i + 1, len(plants)):
            a, b = plants[i], plants[j]
            if a["relative_depth"].get("median") is None or b["relative_depth"].get("median") is None:
                continue
            fb = front_back(a["relative_depth"]["median"], b["relative_depth"]["median"], spread, rule)
            plant_pairs.append({"a": a["plant_id"], "b": b["plant_id"], **fb,
                                "in_front": {"a": a["plant_id"], "b": b["plant_id"]}.get(fb.get("in_front")), "provenance": "proposal:depth (relative) + front_back_rule"})

    # petioles: owner answers of this photo, otherwise not available
    answers = _owner_answers(cfg, photo_id)
    petioles, attachments, bases, all_points = [], [], [], []
    if answers:
        organs_list = [{"id": l["leaf_id"], "kind": "leaf", "box": organ_attach.poly_box([np.asarray(q, float) for q in l["polygons"]], (h, w)), "width_px": None}
                       for l in leaves if l["polygons"]]
        att_leaves = [{"leaf_id": l["leaf_id"], "polygons": [np.asarray(q, float) for q in l["polygons"]],
                       "centroid": organ_attach.polygon_centroid([np.asarray(q, float) for q in l["polygons"]])} for l in leaves if l["polygons"]]
        leaf_depth = {l["leaf_id"]: l["relative_depth"] for l in leaves}
        for ans in answers:
            origin = np.asarray(ans["crop"][:2], float)
            base = {"xy": (np.asarray(ans["plant_base"]["xy"], float) + origin).tolist(), "visibility": ans["plant_base"]["visibility"],
                    "item_id": ans["item_id"]} if ans.get("plant_base") else None
            if base:
                bases.append(base)
            # owner blade points carry G1 leaf ids; here they belong to the pipeline leaf whose mask holds them
            pts = [{**p, "xy": (np.asarray(p["xy"], float) + origin).tolist()} for p in ans.get("blade_points", [])]
            owner_points = [{**p, "leaf_id": next((l["leaf_id"] for l in att_leaves if organ_attach.polygon_gap(p["xy"], l["polygons"])[0] == 0), None)} for p in pts]
            all_points += owner_points
            for a in ans.get("axial", []):
                if len(a["points"]) < 2:
                    continue
                line = occlusion.resample(np.asarray(a["points"], float) + origin)
                pid = next((c["canopy_id"] for c in canopies if c["box"][0] <= line[0][0] <= c["box"][2] and c["box"][1] <= line[0][1] <= c["box"][3]), None)
                node = f"{ans['item_id']}:{a['axial_id']}"
                end_val = float(backends.bilinear(native, backends.photo_to_native([line[-1]], photo_wh, native.shape))[0])
                blade = organ_attach.blade_end(line, a["width_px"], att_leaves, owner_points, end_val, leaf_depth, spread, ac)
                base_rec = organ_attach.base_end(line, a["width_px"], base, ac)
                petioles.append({"organ_id": node, "organ": a["organ"], "plant_id": pid, "status": "visible_evidence", "provenance": "human (owner G1 line)",
                                 "centreline_xy": line[:: max(1, len(line) // 100)].round(1).tolist() + [line[-1].round(1).tolist()], "width_px": a["width_px"],
                                 "skeleton": {"status": "visible_evidence", "provenance": "human (the owner's centreline; one path)"},
                                 "lean": organ_attach.lean(line, a["width_px"], ac, base["xy"] if base else None)})
                for end, rec in (("blade_end", blade), ("base_end", base_rec)):
                    attachments.append({"organ_id": node, "end": end, "status": rec["status"], "outcome": rec["outcome"], "target": rec.get("target"),
                                        "candidates": [{k: c[k] for k in ("target", "gap_px", "evidence_score", "components", "hypothesis_path", "path_status")} for c in rec["candidates"]],
                                        "evidence_score_note": "heuristic, not a probability"})
                organs_list.append({"id": node, "kind": "line", "box": organ_attach.line_box(line, a["width_px"], (h, w)), "width_px": a["width_px"]})
        overlaps = organ_attach.overlaps(organs_list, (h, w), native, photo_wh, [0, 0, w, h], ac["front_back"], spread)
    else:
        organs_list = [{"id": l["leaf_id"], "kind": "leaf", "box": organ_attach.poly_box([np.asarray(q, float) for q in l["polygons"]], (h, w)), "width_px": None}
                       for l in leaves if l["polygons"]]
        overlaps = organ_attach.overlaps(organs_list, (h, w), native, photo_wh, [0, 0, w, h], ac["front_back"], spread)
    for o in overlaps:
        if o["depth_near_a"].get("n") and o["depth_near_b"].get("n"):
            fb = front_back(o["depth_near_a"]["median"], o["depth_near_b"]["median"], spread, rule)
            o.update({"status": fb["status"], "diff_over_spread": fb["diff_over_spread"], "in_front": {"a": o["a"], "b": o["b"]}.get(fb.get("in_front")),
                      "rule": fb.get("rule")})

    tick("organs_and_relations")
    photo_sha = organ_depth.sha256_file(path)
    return {
        "schema": pc["schema"], "tool": "phone_analysis.organ_pipeline 1.0",
        "photo": {"path": path.as_posix(), "sha256": photo_sha, "photo_id": photo_id, "size_wh": photo_wh, "colour": colour},
        "coordinates": organ_attach.FRAME_NOTE,
        "statuses": {"visible_evidence": "seen in the photo (a detector box, a mask proposal or an owner mark)",
                     "inferred": "a hypothesis across a gap, or a front-back order from the 20 % depth rule (unvalidated)",
                     "unresolved": "competing or missing evidence, or a depth difference below the rule",
                     NOT_AVAILABLE: "this step needs a trained model or an owner mark that does not exist for this photo"},
        "models": {"plants": plant_info, "leaves": leaf_info, "leaf_masks": mask_info,
                   "depth": {k: depth_meta.get(k) for k in ("backend", "model_id", "revision", "licence", "output", "nearer", "native_hw")}},
        "depth": {"values": "relative inverse depth, larger = nearer, no unit, not comparable between photos", "spread_p5_p95": spread,
                  "validation": organ_depth.STATUS, "native_hw": list(native.shape),
                  "map_to_photo": "x = (u + 0.5) * W / w - 0.5, y = (v + 0.5) * H / h - 0.5"},
        "plants": plants,
        "plant_front_back": plant_pairs,
        "leaf_blades": leaves,
        "petioles": petioles if petioles else {"status": NOT_AVAILABLE, "reason": NEEDS_MODEL,
                                                "note": "no owner G1 lines for this photo; a trained axial-organ model is phase G4"},
        "attachments": attachments if attachments else {"status": NOT_AVAILABLE, "reason": NEEDS_MODEL},
        "plant_bases": ([{"xy": b["xy"], "visibility": b["visibility"], "status": "visible_evidence" if b["visibility"] == "visible" else "inferred",
                          "provenance": f"human (owner G1 point, {b['item_id']})"} for b in bases] if bases else {"status": NOT_AVAILABLE, "reason": NEEDS_MODEL}),
        "blade_keypoints": ({"status": "visible_evidence", "provenance": "human (owner G1 points)", "points": all_points} if all_points else
                            {"status": NOT_AVAILABLE, "reason": NEEDS_MODEL, "note": "no owner point; geometric base/tip candidates need petiole ends"}),
        "front_back": [{k: v for k, v in o.items() if k not in ("depth_overlap",)} for o in overlaps],
        "not_available": ["petiole masks without owner lines (G4)", "minimum-cost path on an organ-probability map (G4)",
                          "metric size or 3D position (single view, relative depth)"],
        "seconds": round(time.perf_counter() - started, 1),
        "seconds_by_step": {**steps, "note": "the first call in a process also loads the models (cached afterwards)"},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m phone_analysis.organ_pipeline", description="One photo -> one JSON (organs, depth, front-back).")
    parser.add_argument("photo")
    parser.add_argument("--photo-id")
    parser.add_argument("--out")
    parser.add_argument("--no-leaf-masks", action="store_true")
    args = parser.parse_args(argv)
    result = analyze(args.photo, photo_id=args.photo_id, leaf_masks=not args.no_leaf_masks)
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if args.out:
        out = Path(args.out)
        if out.exists():
            print(f"would overwrite {out}", file=sys.stderr)
            return 2
        out.write_text(text, encoding="utf-8")
        print(json.dumps({"ok": True, "out": out.as_posix(), "seconds": result["seconds"], "plants": len(result["plants"]),
                          "leaves": len(result["leaf_blades"]), "petioles": result["petioles"] if isinstance(result["petioles"], dict) else len(result["petioles"])}))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
