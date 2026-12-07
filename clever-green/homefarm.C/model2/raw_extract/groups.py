"""Same-plant table: the values of one run's records side by side per owner-confirmed plant group. Reads records only.

python -I groups.py RUN_DIR "A=IMG_1001,IMG_1002,IMG_1003" "B=..."   -> RUN_DIR/groups.csv, RUN_DIR/groups.md
Raw values only: no judgement on whether a spread is small or large.
"""
import csv
import json
import sys
from pathlib import Path

HEAD = ["group", "photo", "leaves", "leaf_area_px_sum", "leaf_area_frac_of_photo", "largest_leaf_area_frac", "largest_leaf_aspect_ratio",
        "largest_leaf_solidity", "largest_leaf_L_p50", "largest_leaf_a_p50", "largest_leaf_b_p50", "largest_leaf_hue_mean_deg",
        "canopy_box_score", "petiole_candidates"]


def row(group, record):
    px = record["photo"]["width_px"] * record["photo"]["height_px"]
    leaves = [l for l in record["leaves"] if "area_px" in l.get("morphology", {})]
    big = max(leaves, key=lambda l: l["morphology"]["area_px"], default=None)
    col = (big or {}).get("colour_absolute", {})
    lab = col.get("lab_photometric_corrected_percentiles")
    mid = col.get("percentile_levels", []).index(50) if lab else None
    area = sum(l["morphology"]["area_px"] for l in leaves)
    return [group, record["photo"].get("file_name", ""), len(record["leaves"]), area, round(area / px, 4),
            round(big["morphology"]["area_px"] / px, 4) if big else "", big["morphology"]["aspect_ratio"] if big else "",
            big["morphology"]["solidity"] if big else "", *([lab[k][mid] for k in "Lab"] if lab else ["", "", ""]),
            col.get("hue_circular_mean_deg", ""), record["plant"]["canopy_box"].get("score", ""), len(record.get("petioles", []))]


def main():
    run = Path(sys.argv[1])
    rows = []
    for spec in sys.argv[2:]:
        group, names = spec.split("=")
        for name in names.split(","):
            r = row(group, json.loads((run / "photos" / name / "core" / "raw.json").read_text(encoding="utf-8")))
            r[1] = name
            rows.append(r)
    with open(run / "groups.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([HEAD, *rows])
    md = ["| " + " | ".join(HEAD) + " |", "|" + "---|" * len(HEAD), *("| " + " | ".join(str(v) for v in r) + " |" for r in rows)]
    (run / "groups.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
