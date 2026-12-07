"""Dry run of raw_extract: each photo x {core, extended} x 2 runs, plus every open variant measured (nothing chosen).

Writes <out>/photos/<photo_id>/<tier>/..., <out>/validation/{coverage,runtime,variants}.csv, reproducibility.json,
overlays/, index.csv and report_tables.md (tables only; report.md with the findings is written after reading them).

python -I dryrun.py --out RUN_DIR PHOTO [PHOTO ...]
"""
import argparse
import copy
import csv
import gzip
import io
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import psutil

sys.path.append(str(Path(__file__).resolve().parents[1]))
from raw_extract import extract as X, measures as M  # noqa: E402

VOLATILE = ("timestamp", "runtime_s")


def stable(record) -> bytes:
    r = copy.deepcopy(record)
    for k in VOLATILE:
        r["provenance"].pop(k, None)
    return json.dumps(r, ensure_ascii=False, sort_keys=True).encode()


def js(o) -> int:
    return len(json.dumps(o, ensure_ascii=False, indent=1).encode())


def npz_bytes(arrs) -> int:
    b = io.BytesIO()
    np.savez_compressed(b, **arrs)
    return b.getbuffer().nbytes


def rewrap(o, form):
    """O1 wrapper forms from the group-_meta record: 'full' = the group's meta copied onto every value, 'bare' = no meta."""
    if isinstance(o, list):
        return [rewrap(v, form) for v in o]
    if not isinstance(o, dict):
        return o
    m = o.get("_meta")
    out = {}
    for k, v in o.items():
        if k == "_meta":
            continue
        if isinstance(v, dict) or m is None:
            out[k] = rewrap(v, form)
        else:
            out[k] = {"value": v, **m} if form == "full" else v
    return out


def coverage(record):
    """Counts only: (field group, state) -> n, over leaves / petioles / plant."""
    n = {}
    add = lambda g, s: n.__setitem__((g, s), n.get((g, s), 0) + 1)
    def group(name, g):
        if isinstance(g, dict) and "_meta" in g:
            mt = g["_meta"]["measurement_type"]
            add(name, f"unresolved:{g['_meta'].get('unresolved_reason')}" if mt == "unresolved" else
                ("value, app would withhold:" + g["_meta"]["values_withheld_reason"]) if g["_meta"].get("values_withheld_reason") else "value")
    for leaf in record.get("leaves", []):
        add("leaf.mask", "value" if "file" in leaf["mask"] else "unresolved:" + leaf["mask"]["unresolved_reason"])
        for k, g in leaf.items():
            group("leaf." + k, g)
        for k, p in leaf.get("keypoints", {}).items():
            add("leaf.keypoints." + k, "value" if p["visibility"] else f"unresolved:{p.get('unresolved_reason')}")
    for pet in record.get("petioles", []):
        for k, p in pet["points"].items():
            add("petiole.points." + k, "value" if p["visibility"] else f"unresolved:{p.get('unresolved_reason')}")
        add("petiole.leaf_association", pet["leaf_association"]["status"])
    for k, g in record.get("plant_geometry", {}).items():
        group("plant_geometry." + k, g)
    for k in ("canopy_box", "pot_box"):
        b = record.get("plant", {}).get(k, {})
        add("plant." + k, "value" if "xyxy" in b else "unresolved:" + str(b.get("unresolved_reason")))
    return n


def overlay(ctx, record, k2_fallback):
    img = np.ascontiguousarray(ctx["rgb"][:, :, ::-1])
    t = max(2, img.shape[0] // 700)
    if ctx["canopy"]:
        x0, y0, x1, y1 = (int(v) for v in ctx["canopy"])
        cv2.rectangle(img, (x0, y0), (x1, y1), (255, 255, 255), t)
    for c in ctx["leaves"]:
        x0, y0, x1, y1 = (int(v) for v in c["box"])
        cv2.rectangle(img, (x0, y0), (x1, y1), (255, 200, 0), t)
        cv2.putText(img, c["id"], (x0, max(30, y0 - 8)), cv2.FONT_HERSHEY_SIMPLEX, t / 2.5, (255, 200, 0), t)
        if c["mask"] is not None:
            cv2.polylines(img, [c["contour"].reshape(-1, 1, 2)], True, (0, 255, 255), t)
            cv2.circle(img, tuple(int(v) for v in c["tip"]), 4 * t, (0, 0, 255), -1)       # red = derived tip
            cv2.circle(img, tuple(int(v) for v in c["base"]), 4 * t, (255, 0, 0), -1)      # blue = derived base
    in_record = [(0, 0, [(p[k], 0) for k in X.K2["names"]]) for p in ctx["petioles"]]
    for dets, col in ((in_record, (0, 255, 0)), (k2_fallback, (255, 0, 255))):   # green = in the record, magenta = fallback-crop variant only
        for _, _, kps in dets:
            pts = [tuple(int(v) for v in xy) for xy, _ in kps if xy is not None]
            for a, b in zip(pts, pts[1:]):
                cv2.line(img, a, b, col, t)
            for p in pts:
                cv2.circle(img, p, 3 * t, col, -1)
    s = 1400 / max(img.shape[:2])
    return cv2.imencode(".jpg", cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()


def variants(photo, record, ctx, models):
    """Every open choice measured on the extended run's pixels. -> rows (photo, family, variant, metric, value), fallback K2 dets."""
    rows = []
    row = lambda fam, var, metric, val: rows.append((photo, fam, var, metric, val))
    timed = lambda f: (lambda t: (f(), time.perf_counter() - t))(time.perf_counter())
    # O1 wrapper form
    for form, rec in (("group_meta (as written)", record), ("full wrapper on every value", rewrap(record, "full")), ("bare values, no meta", rewrap(record, "bare"))):
        b = json.dumps(rec, ensure_ascii=False, indent=1).encode()
        row("O1 wrapper", form, "raw_json_bytes", len(b))
        row("O1 wrapper", form, "raw_json_gzip_bytes", len(gzip.compress(b, mtime=0)))
    leaves = [c for c in ctx["leaves"] if c["mask"] is not None]
    # O2 contour N and smoothing
    for n in (64, 128, 256):
        for frac in (0.01, 0.02, 0.05):
            t = time.perf_counter()
            out = [M.contour_block(c["mc"], c["tip"] - c["off"][::-1], c["base"] - c["off"][::-1], n, frac) for c in leaves]
            dt = time.perf_counter() - t
            var = f"N={n} smooth={frac}"
            row("O2 contour", var, "seconds_per_leaf", round(dt / max(len(leaves), 1), 4))
            row("O2 contour", var, "contours_npz_bytes_resampled+normalised", npz_bytes({f"{i}{k}": a[k] for i, (_, a) in enumerate(out) for k in ("contour_resampled_xy", "contour_normalised")}) if out else 0)
            row("O2 contour", var, "json_bytes_contour_scalars", sum(js(s) for s, _ in out))
            if out:
                row("O2 contour", var, "polygon_area_over_mask_area_min", round(min(cv2.contourArea(a["contour_resampled_xy"]) / c["area"] for c, (_, a) in zip(leaves, out)), 4))
                row("O2 contour", var, "curvature_p99_x_sqrt_area_per_leaf", json.dumps([s["curvature_signed_percentiles_x_sqrt_area"][-1] for s, _ in out]))
    # O9 crop margin / fallback x O8 map kinds
    cols = [c["colour"] for c in ctx["leaves"]]
    boxes = [c["box"] for c in ctx["leaves"]]
    W, H = ctx["wh"]
    base = ("L", "a", "b", "de2000", "shading_surface")
    crops = {f"{kind} margin={m}": X.crop_box(ctx["canopy"] if kind == "canopy_box" else None, boxes, ctx["wh"], m)[0]
             for kind in (("canopy_box",) if ctx["canopy"] else ()) + ("leaf_box_union",) for m in (0.0, 0.05, 0.10)}
    crops["full_photo"] = [0, 0, W, H]
    for name, crop in crops.items():
        if crop is None:
            continue
        maps, dt = timed(lambda: X.colour_maps(cols, crop))
        row("O9 crop", name, "crop_wh", f"{crop[2] - crop[0]}x{crop[3] - crop[1]}")
        row("O9 crop", name, "color_maps_npz_bytes (O8a)", npz_bytes(maps))
        row("O9 crop", name, "seconds", round(dt, 3))
        row("O9 crop", name, "leaf_pixels_inside_share", round(float(maps["mask_valid"].sum()) / max(sum(len(c["px"]) for c in cols if c), 1), 4))
    ref = next(iter(crops.values()))
    if ref is not None:
        for name, kw in (("a: L,a,b,dE,shading float16", {}), ("b: a + hue, chroma", {"kinds": base + ("chroma", "hue")}),
                         ("d: a at half resolution", {"step": 2}), ("d: b at half resolution", {"kinds": base + ("chroma", "hue"), "step": 2}),
                         ("masks only (3 bool maps)", {"kinds": ()})):
            maps, dt = timed(lambda: X.colour_maps(cols, ref, **kw))
            row("O8 colour maps", name, "npz_bytes", npz_bytes({k: (np.packbits(v) if v.dtype == bool else v) for k, v in maps.items()}))
            row("O8 colour maps", name, "raw_bytes", sum((v.size + 7) // 8 if v.dtype == bool else v.nbytes for v in maps.values()))
            row("O8 colour maps", name, "seconds", round(dt, 3))
        # c: only the pixels inside leaf masks, as flat per-leaf vectors + coordinates
        flat = {f"{c['id']}_{k}": v for c, col in zip(ctx["leaves"], cols) if col for k, v in
                (("xy", np.stack([col["px"], col["py"]], 1).astype(np.uint16)), ("lab", col["lab"].astype(np.float16)), ("de", col["de"].astype(np.float16)))}
        row("O8 colour maps", "c: leaf pixels only (flat xy uint16 + Lab, dE float16)", "npz_bytes", npz_bytes(flat) if flat else 0)
        row("O8 colour maps", "e: no maps, statistics only", "npz_bytes", 0)
    for c in (c for c in cols if c):                                    # float16 precision
        row("float16", "Lab map", "max_abs_error_L", round(float(np.abs(c["lab"][:, 0] - c["lab"][:, 0].astype(np.float16)).max()), 5))
        row("float16", "dE2000 map", "max_abs_error", round(float(np.abs(c["de"] - c["de"].astype(np.float16)).max()), 5))
    row("float16", "depth native map", "max_abs_error", round(float(np.abs(ctx["native"] - ctx["native"].astype(np.float16)).max()), 5))
    row("float16", "depth native map", "value_range", f"{ctx['native'].min():.4f}..{ctx['native'].max():.4f}")
    # O13 regional grid
    for g in (3, 4, 5):
        t = time.perf_counter()
        size = 0
        for c in (c for c in cols if c):
            ys, xs = c["py"] - c["py"].min(), c["px"] - c["px"].min()
            h, w = ys.max() + 1, xs.max() + 1
            size += js(M.binned(np.minimum(ys * g // h, g - 1) * g + np.minimum(xs * g // w, g - 1), g * g, c["lab"], c["de"]))
        row("O13 grid", f"{g}x{g}", "json_bytes_all_leaves", size)
        row("O13 grid", f"{g}x{g}", "seconds_all_leaves", round(time.perf_counter() - t, 4))
        row("O13 grid", f"{g}x{g}", "min_px_in_a_cell", min((min(M.binned(np.minimum((c["py"] - c["py"].min()) * g // (np.ptp(c["py"]) + 1), g - 1) * g + np.minimum((c["px"] - c["px"].min()) * g // (np.ptp(c["px"]) + 1), g - 1), g * g, c["lab"], c["de"])["n_px"]) for c in cols if c), default=None))
    # O15 / O7 / O11: per-leaf seconds from the extended run's own timers
    n = max(len(leaves), 1)
    for k, v in ctx["clock"].items():
        if k.startswith("texture_") or k in ("dinov2", "leaf_skeleton", "leaf_geometry", "leaf_colour", "leaf_depth"):
            fam = "O15 texture" if k.startswith("texture_") else "O7 DINOv2" if k == "dinov2" else "O11 skeleton" if k == "leaf_skeleton" else "per-leaf stages"
            row(fam, k, "seconds_per_leaf", round(v / n, 4))
    for leaf in record["leaves"]:
        for key, fam in (("texture", "O15 texture"), ("skeleton", "O11 skeleton")):
            if key in leaf:
                row(fam, f"{key} group {leaf['leaf_local_id']}", "json_bytes", js(leaf[key]))
    # O4 / O9: K2 on every crop that could stand in for a missing canopy box (measured only; never written into the record)
    k2_out = []
    for name, crop in crops.items():
        if crop is None or " margin=0.05" in name:
            continue
        dets, dt = timed(lambda: X.k2_predict(models.k2, ctx["rgb"], crop))
        scores = [s for _, _, kps in dets for _, s in kps]
        gone = [s for _, _, kps in dets for xy, s in kps if xy is None]
        kept = [s for _, _, kps in dets for xy, s in kps if xy is not None]
        row("K2 crop", name, "seconds", round(dt, 3))
        row("K2 crop", name, "petiole_candidates", len(dets))
        row("K2 crop", name, "candidate_box_scores", json.dumps([round(d[1], 3) for d in dets]))
        row("K2 crop", name, "keypoints_total / with_coordinates", f"{len(scores)} / {len(kept)}")
        row("K2 crop", name, "max_score_without_coordinates", round(max(gone), 4) if gone else None)
        row("K2 crop", name, "min_score_with_coordinates", round(min(kept), 4) if kept else None)
        if name.startswith("leaf_box_union margin=0.1"):
            k2_out = dets
    return rows, k2_out


def table(rows, head):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(str(v) for v in r) + " |" for r in rows])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("photos", nargs="+")
    a = ap.parse_args()
    out = Path(a.out)
    (out / "validation" / "overlays").mkdir(parents=True, exist_ok=True)
    proc = psutil.Process()
    rss0 = proc.memory_info().rss
    t0 = time.perf_counter()
    models = X.Models(dino=True)
    load = {**{k: round(v, 2) for k, v in models.load_s.items()}, "total": round(time.perf_counter() - t0, 2), "rss_mb_after_load": round(proc.memory_info().rss / 2 ** 20)}
    runtime, cov, var, repro, index, summary = [], {}, [], {}, [], []
    for photo in a.photos:
        pid = Path(photo).stem
        for tier in ("core", "extended"):
            recs = []
            for run in (1, 2):
                t = time.perf_counter()
                record, store, ctx = X.extract(photo, models, tier)
                wall = time.perf_counter() - t
                checks = X.check(record)
                recs.append((stable(record), {f"{f}/{k}": X.sha(v.tobytes()) for f, d in store.files.items() for k, v in d.items()}, ctx["graph_bytes"]))
                runtime += [(pid, tier, run, k, round(v, 3)) for k, v in ctx["clock"].items()] + [(pid, tier, run, "TOTAL wall", round(wall, 3))]
                summary.append((pid, tier, run, round(wall, 2), round(proc.memory_info().rss / 2 ** 20), round(proc.memory_info().peak_wset / 2 ** 20)))
            repro[f"{pid}/{tier}"] = {"json_identical_except_" + "+".join(VOLATILE): recs[0][0] == recs[1][0], "arrays_identical": recs[0][1] == recs[1][1],
                                      "structural_graph_identical": recs[0][2] == recs[1][2], "n_arrays": len(recs[0][1]), "unit_checks_passed": checks}
            sizes = X.write(record, store, ctx, out / "photos" / pid / tier)
            index += [(f"photos/{pid}/{tier}/{f}", n) for f, n in sizes.items()]
            for (g, s), n in coverage(record).items():
                cov[(pid, tier, g, s)] = n
        rows, k2_fb = variants(pid, record, ctx, models)                 # on the extended run
        var += rows
        (out / "validation" / "overlays" / f"{pid}.jpg").write_bytes(overlay(ctx, record, k2_fb))
    # caller flag (O3): nothing extracted, still a valid record
    record, _, _ = X.extract(a.photos[0], models, "core", not_alocasia=True)
    repro["not_alocasia_flag"] = {"status": record["status"], "keys": sorted(record), "unit_checks_passed": X.check(record)}
    repro["volatile_keys"] = ["provenance." + k for k in VOLATILE]
    v = out / "validation"
    def save(name, head, rows):
        with open(v / name, "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerows([head] + list(rows))
    save("runtime.csv", ("photo", "tier", "run", "stage", "seconds"), runtime)
    save("coverage.csv", ("photo", "tier", "field", "state", "n"), [(*k, n) for k, n in sorted(cov.items())])
    save("variants.csv", ("photo", "choice", "variant", "metric", "value"), var)
    (v / "reproducibility.json").write_text(json.dumps(repro, ensure_ascii=False, indent=1), encoding="utf-8")
    index += [(f"validation/{p.relative_to(v).as_posix()}", p.stat().st_size) for p in sorted(v.rglob("*")) if p.is_file()]
    with open(out / "index.csv", "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows([("file", "bytes")] + index)
    tier_bytes = {}
    for f, n in index:
        p = f.split("/")
        if p[0] == "photos":
            tier_bytes.setdefault((p[1], p[2]), {})[p[3]] = n
    files = sorted({f for d in tier_bytes.values() for f in d})
    md = ["# raw_extract dry run — measured tables", "", f"Generated by `model2/raw_extract/dryrun.py`. CPU only. Model load (s): `{json.dumps(load)}`; process RSS before load {round(rss0 / 2 ** 20)} MB.", "",
          "## Wall time and memory per extraction", "", table(summary, ("photo", "tier", "run", "wall s", "RSS MB", "peak working set MB (process, cumulative)")), "",
          "## Stage seconds (run 2 = warm)", "",
          table([(p, t, s, sec) for p, t, r, s, sec in runtime if r == 2], ("photo", "tier", "stage", "seconds")), "",
          "## Output bytes per photo and tier", "", table([(p, t, *[d.get(f, "") for f in files], sum(d.values())) for (p, t), d in sorted(tier_bytes.items())], ("photo", "tier", *files, "total")), "",
          "## Reproducibility (2 runs, same process)", "", table([(k, *[d[x] for x in list(d)[:4]]) for k, d in repro.items() if "/" in k], ("photo/tier", "json identical", "arrays identical", "graph identical", "n arrays")), "",
          "## Coverage (counts)", "", table([(*k, n) for k, n in sorted(cov.items()) if k[1] == "extended"], ("photo", "tier", "field", "state", "n")), "",
          "## Variants (nothing chosen)", "", table(var, ("photo", "choice", "variant", "metric", "value")), ""]
    (out / "report_tables.md").write_text("\n".join(md), encoding="utf-8")
    print(json.dumps({"load": load, "summary": summary, "repro": {k: (d.get("json_identical_except_timestamp+runtime_s"), d.get("arrays_identical")) for k, d in repro.items() if "/" in k}}, indent=1))


if __name__ == "__main__":
    main()
