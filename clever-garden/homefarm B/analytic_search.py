"""Closed-form stereo layout grid for Homefarm B (no scenes, no rendering).

For every frame height x plant height x camera half-offsets on the plate x FOV:
disparity range, stereo overlap on the bed, predicted depth sigma
(sigma_z = Z^2 * sigma_d / (f * B)).
Frame: origin = bed corner at rail height, x long side, y short side, z up, cm.
Cameras sit at plate centre -+ (half_offset_x, half_offset_y); the upper frame
(cameras + lamps) sits frame_above_top_cm above the plant top.

Usage: python analytic_search.py [--spec spec/spec_form.json] [--config config/analytic.json]
Output: runs/<run_id>/analytic_grid.csv, runs/<run_id>/run.json

shortcut: pinhole, parallel cameras, flat planes, plate centred on the bed; no occlusion,
no toe-in, no depth of field, lamp layout bars_on_upper_frame only. Upgrade to the Tier 1
ray-cast when leaf occlusion or lowered lamp bars matter.
"""
import argparse
import csv
import hashlib
import json
import math
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent


def focal_px(width_px, height_px, fov_diag_deg):
    return math.hypot(width_px, height_px) / 2 / math.tan(math.radians(fov_diag_deg) / 2)


def overlap_bed_ratio(dist_cm, f, res, half_off_xy, bed_xy):
    """Share of the bed seen by both cameras on a plane dist_cm below them."""
    ratio = 1.0
    for axis in (0, 1):
        half = dist_cm * res[axis] / 2 / f
        centre = bed_xy[axis] / 2
        lo = max(0.0, centre + abs(half_off_xy[axis]) - half)
        hi = min(bed_xy[axis], centre - abs(half_off_xy[axis]) + half)
        ratio *= max(0.0, hi - lo) / bed_xy[axis]
    return ratio


def evaluate(frame_above_top, plant_h, half_off_xy, fov, res, bed_xy, min_off_y, cfg):
    f = focal_px(res[0], res[1], fov)
    baseline = 2 * math.hypot(*half_off_xy)
    dist_top, dist_rail = frame_above_top, frame_above_top + plant_h
    disp_top = f * baseline / dist_top
    scale = next((s for s in cfg["downscales"] if disp_top * s <= cfg["num_disparities"]), None)
    reasons = []
    if half_off_xy[1] < min_off_y:
        reasons.append("camera inside the middle lamp bar clearance")
    row = {
        "baseline_cm": round(baseline, 2),
        "f_px": round(f, 1),
        "disp_top_px": round(disp_top, 1),
        "disp_rail_px": round(f * baseline / dist_rail, 1),
        "downscale": scale,
        "overlap_bed_ratio_top": round(overlap_bed_ratio(dist_top, f, res, half_off_xy, bed_xy), 3),
        "overlap_bed_ratio_rail": round(overlap_bed_ratio(dist_rail, f, res, half_off_xy, bed_xy), 3),
        "sigma_z_top_cm": None,
        "sigma_z_rail_cm": None,
    }
    if scale is None:
        reasons.append("max disparity exceeds num_disparities at every downscale")
    else:
        k = cfg["sigma_d_px"] / (f * scale * baseline)
        row["sigma_z_top_cm"] = round(dist_top**2 * k, 3)
        row["sigma_z_rail_cm"] = round(dist_rail**2 * k, 3)
        if row["sigma_z_rail_cm"] > cfg["sigma_z_max_cm"]:
            reasons.append("sigma_z at rail above sigma_z_max_cm")
    row["status"] = "rejected" if reasons else "pass"
    row["reason"] = "; ".join(reasons)
    return row


def steps(rng, step):
    n = round((rng[1] - rng[0]) / step)
    return [rng[0] + i * step for i in range(n + 1)]


def self_check():
    # A layout, hand-computed: f = 1049 px, 586 px disparity and 33.6 % bed overlap at 40 cm.
    f = focal_px(1280, 720, 70)
    assert abs(f - 1048.7) < 0.5, f
    assert abs(f * math.hypot(20, 10) / 40 - 586) < 1
    assert abs(overlap_bed_ratio(40, f, (1280, 720), (10, 5), (50, 30)) - 0.336) < 0.002
    # Build manual table (rail plane, 60 x 47 deg view, A offsets): 30/40/50/60 cm -> 16/43/76/~100 %.
    res = (2 * math.tan(math.radians(30)), 2 * math.tan(math.radians(23.5)))
    for dist, want in ((30, 0.16), (40, 0.43), (50, 0.76), (60, 0.99)):
        got = overlap_bed_ratio(dist, 1, res, (10, 5), (50, 30))
        assert abs(got - want) < 0.01, (dist, got)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", default=HERE / "spec" / "spec_form.json", type=Path)
    ap.add_argument("--config", default=HERE / "config" / "analytic.json", type=Path)
    args = ap.parse_args()
    self_check()

    spec_bytes = args.spec.read_bytes()
    spec = json.loads(spec_bytes)
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    spec_hash = hashlib.sha256(spec_bytes).hexdigest()[:12]
    sp, cam = spec["space"], spec["cameras"]

    bed_xy = (sp["bed_x_cm"]["value"], sp["bed_y_cm"]["value"])
    res = cam["resolution_px"]["value"]
    if cfg["image_width_along"] != "x":
        res = res[::-1]
    frame = cam["plate_height_above_plant_top_cm"]
    fov = cam["fov_diagonal_nominal_deg"]
    ox, oy = cam["cam_half_offset_x_cm"], cam["cam_half_offset_y_cm"]
    a_off = (ox["value"], oy["value"])
    offsets = sorted({(x, y) for x in steps(ox["range"], ox["step"]) for y in steps(oy["range"], oy["step"])
                      if (x, y) != (0, 0)} | {a_off})
    min_off_y = sp["led_bar_width_cm"]["value"] / 2 + cfg["camera_clear_margin_cm"]

    rows = []
    for fov_deg in steps(fov["range"], fov["step"]):
        for h in steps(frame["range"], frame["step"]):
            for plant_h in cfg["plant_heights_cm"]:
                for off in offsets:
                    row = {"fov_diag_deg": fov_deg, "frame_above_top_cm": h, "plant_height_cm": plant_h,
                           "cam_half_offset_x_cm": off[0], "cam_half_offset_y_cm": off[1],
                           "is_A_layout": h == frame["value"] and off == a_off}
                    row.update(evaluate(h, plant_h, off, fov_deg, res, bed_xy, min_off_y, cfg))
                    rows.append(row)

    run_dir = HERE / "runs" / f"{datetime.now():%Y%m%d_%H%M%S}_{spec_hash}"
    run_dir.mkdir(parents=True)
    with open(run_dir / "analytic_grid.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (run_dir / "run.json").write_text(json.dumps(
        {"spec_hash": spec_hash, "spec": str(args.spec), "config": cfg, "min_half_offset_y_cm": min_off_y,
         "rows": len(rows), "passed": sum(r["status"] == "pass" for r in rows)}, indent=2), encoding="utf-8")

    # Console summary: per layout, the worst case over plant heights at the nominal FOV.
    cols = ["frame_above_top_cm", "cam_half_offset_x_cm", "cam_half_offset_y_cm", "baseline_cm", "disp_top_px",
            "downscale", "overlap_bed_ratio_top", "sigma_z_rail_cm", "status"]
    worst = {}
    for r in rows:
        if r["fov_diag_deg"] != fov["value"]:
            continue
        key = (r["frame_above_top_cm"], r["cam_half_offset_x_cm"], r["cam_half_offset_y_cm"])
        w = worst.get(key)
        if w is None or (r["status"], r["sigma_z_rail_cm"] or 9e9) > (w["status"], w["sigma_z_rail_cm"] or 9e9):
            worst[key] = r
    best = sorted((r for r in worst.values() if r["status"] == "pass"),
                  key=lambda r: (-r["overlap_bed_ratio_top"], r["sigma_z_rail_cm"]))[:8]
    print(f"run: {run_dir}\nrows {len(rows)}, nominal FOV layouts pass {sum(r['status'] == 'pass' for r in worst.values())}/{len(worst)}")
    print("\t".join(cols))
    for r in [r for r in worst.values() if r["is_A_layout"]] + best:
        print("\t".join(str(r[c]) for c in cols) + ("\t<- A layout" if r["is_A_layout"] else ""))


if __name__ == "__main__":
    main()
