"""The owner's view of phase S2: every measured plant with its photo, its check image and its values.

  python -m phone_analysis.plant_state_report        # plant unit -> runs/<run_id>/S2_report.html
  python -m phone_analysis.plant_state_report leaf   # leaf unit  -> runs/<run_id>/S2_report_leaf.html
(rebuilt each time; a view, not data)

Reads data/features/plant_state.csv, the owner's answers and runs/<run_id>/random_sample_check.json. It computes
nothing new and writes no verdict: the numbers are shown next to what the owner ticked.
"""

import csv
import json
import os
import sys
from collections import defaultdict

from phone_analysis import common, plant_mask

TEMPLATE = common.REPO_ROOT / "phone_analysis" / "plant_state_report.html"


def _rows(path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def build(cfg: dict, unit: str = "plant") -> None:
    fc = cfg["features_leaf" if unit == "leaf" else "features"]
    rdir = common.REPO_ROOT / "runs" / cfg["run_id"]
    target = common.REPO_ROOT / (fc.get("report") or cfg["page"]["report"])
    number = lambda v: None if v == "" else float(v)
    leaves, previous = defaultdict(list), {}
    if unit == "leaf":   # the leaves of each plant, and the plant-unit shares of the first pass for comparison
        for r in _rows(common.REPO_ROOT / fc["out_leaf_csv"]):
            leaves[r["crop_id"]].append({"leaf_id": r["leaf_id"], "source": r["leaf_source"], "measured": r["measured"] == "True", "reason": r["reason"], "tone": r["tone"],
                                         **{k: number(r[k]) for k in r if k.startswith("offcolour_share_") or k in ("ref_dE_to_plant", "pattern_share", "leaf_area_px")}})
        previous = {r["crop_id"]: {k: number(v) for k, v in r.items() if k.startswith("offcolour_share_")} for r in _rows(common.REPO_ROOT / cfg["features"]["out_csv"])}
    with open(common.REPO_ROOT / fc["out_csv"], encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    states = plant_mask.read_answers(common.REPO_ROOT / cfg["page"]["state_human_dir"], "plant_state")
    masks = plant_mask.read_answers(common.REPO_ROOT / cfg["page"]["mask_human_dir"], "plant_mask")
    check_dir = common.REPO_ROOT / fc["check_dir"]
    rel = os.path.relpath(check_dir, target.parent).replace("\\", "/")
    skip = {"hist_da", "hist_db", "mask_source", "params_sha256", "colour_level", "change_reason", "photo_id", "canopy_id"}
    text = {"crop_id", "group", "sample", "mask_verdict", "tone"}
    items = []
    for r in rows:
        a = masks.get(r["crop_id"], {})
        items.append({**{k: (v if k in text else number(v)) for k, v in r.items() if k not in skip},
                      "leaves": leaves.get(r["crop_id"], []), "previous": previous.get(r["crop_id"]),
                      "states": states.get(r["crop_id"], {}).get("states", []),
                      "edits": {k: len(a.get(k, [])) for k in ("removed_parts", "merged_parts", "added", "subtracted")},
                      "has_pattern_image": (check_dir / f"{r['crop_id']}_pattern.jpg").exists()})
    data = {"run_id": cfg["run_id"], "unit": unit, "images": rel, "k": fc["offcolour_k"], "check_k": fc["check_image"]["k"], "colours": fc["check_image"]["colours"],
            "pattern_colour": fc["check_image"]["pattern_colour"], "direction": fc["direction"], "edge_band_share": fc["edge_band_share"],
            "params_sha256": rows[0]["params_sha256"] if rows else None, "state_names": cfg["page"]["states"],
            "check": {k: v for k, v in plant_mask._json(rdir / "random_sample_check.json").items() if k != "canopies"}, "items": items}
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*DATA*/null", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    target.write_text(html, encoding="utf-8", newline="\n")
    print(json.dumps({"tool": "plant_state_report", "unit": unit, "report": target.as_posix(), "plants": len(items)}))


if __name__ == "__main__":
    build(plant_mask.load(), sys.argv[1] if len(sys.argv) > 1 else "plant")
