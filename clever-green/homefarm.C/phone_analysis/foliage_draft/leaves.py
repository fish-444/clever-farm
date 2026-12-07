"""Sections 3-4 and 2 on the PC, after the SAM kernel: measure -> (thresholds chosen from the histograms) -> filter
-> canopy groups.

  python -m phone_analysis.foliage_draft.leaves measure   # metrics of every SAM mask + histograms
  python -m phone_analysis.foliage_draft.leaves filter    # needs runs/<run_id>/thresholds_chosen.json
  python -m phone_analysis.foliage_draft.leaves groups    # canopy features, 2-cluster k-means, group plot

Inputs: runs/<run_id>/outputs/sam/masks/<file_id>.json. Outputs under data/labels/foliage_leaf_mask/auto/<run_id>/
(never human/) and plots/tables under runs/<run_id>/.
"""

import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image

from phone_analysis import colour, common
from phone_analysis.foliage_draft import groups, kernels, leaf_filter, run

METRICS = ("predicted_iou", "stability", "box_share", "solidity", "clean_over_raw")


def _measure_one(job):
    fid, sam_path, orig_size, scale, out_path = job
    cfg = run.load()
    config = common.load(common.REPO_ROOT / "config" / "config.json")
    doc = json.loads(open(sam_path, encoding="utf-8").read())
    rows = leaf_filter.measure_photo(doc, tuple(orig_size), scale, leaf_filter.clean_params(config), cfg["sam"])
    for r in rows:
        r.pop("polygons_raw", None)
        r["file_id"] = fid
    run.write_new(out_path, {"file_id": fid, "label_source": run.LABEL_SOURCE, "rows": rows})
    return [{k: r.get(k) for k in ("file_id", "canopy_id", "mask_id", "stage", "drop_reason", "predicted_iou", "stability", "raw_area_px",
                                    "clean_area_px", "box_share", "solidity", "photo_border", "crop_edge", "larger_than_box")} for r in rows]


def measure(cfg):
    rdir, ldir = run.run_dir(cfg), run.leaf_dir(cfg)
    photos = {p["file_id"]: p for p in kernels.load_json(rdir / "photos.json")["photos"]}
    sam_dir = rdir / "outputs" / "sam" / "masks"
    jobs = [(p.stem, str(p), photos[p.stem]["orig_size"], photos[p.stem]["scale"], str(ldir / "candidates" / f"{p.stem}.json"))
            for p in sorted(sam_dir.glob("*.json"))]
    (ldir / "candidates").mkdir(parents=True, exist_ok=True)
    table = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for rows in pool.map(_measure_one, jobs, chunksize=2):
            table += rows
    with open(run.write_new(rdir / "leaf_candidates_metrics.csv", "", text=True), "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows(table)
    measured = [r for r in table if r["stage"] == "measured"]
    for r in measured:
        r["clean_over_raw"] = (r["clean_area_px"] / r["raw_area_px"]) if r.get("clean_area_px") and r.get("raw_area_px") else None
    dist = {}
    for m in METRICS:
        v = np.array([r[m] for r in measured if r.get(m) is not None], np.float64)
        dist[m] = {"n": int(len(v)), "quantiles": {str(q): round(float(np.quantile(v, q)), 5) for q in (0.01, 0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99)}} if len(v) else {"n": 0}
    summary = {"photos": len(jobs), "masks": len(table), "dropped_centre_outside_box": sum(r["stage"] == "dropped" for r in table),
               "measured": len(measured), "larger_than_box": sum(bool(r.get("larger_than_box")) for r in measured),
               "photo_border": sum(bool(r.get("photo_border")) for r in measured), "crop_edge": sum(bool(r.get("crop_edge")) for r in measured),
               "distributions": dist}
    run.write_new(rdir / "filter_distributions.json", summary)
    _histograms(measured, rdir / "filter_histograms.png")
    run.log(cfg, "leaves measure (centre-in-box rule, Step 3 clean-up per instance)",
            f"{len(table)} SAM masks in {len(jobs)} photos; {summary['dropped_centre_outside_box']} centre outside box; {len(measured)} measured")
    print(json.dumps({k: v for k, v in summary.items() if k != "distributions"}))


def _histograms(rows, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 3, figsize=(15, 8))
    for ax, m in zip(axes.flat, METRICS):
        v = np.array([r[m] for r in rows if r.get(m) is not None], np.float64)
        if m == "box_share":
            v = np.log10(np.clip(v, 1e-5, None))
            ax.set_xlabel("log10(clean area / canopy box area)")
        else:
            ax.set_xlabel(m)
        ax.hist(v, bins=80, color="#4a7a4a")
        ax.set_ylabel("masks")
    ax = axes.flat[5]
    x = [r["box_share"] for r in rows if r.get("solidity") is not None]
    y = [r["solidity"] for r in rows if r.get("solidity") is not None]
    ax.scatter(np.log10(np.clip(x, 1e-5, None)), y, s=2, alpha=0.3)
    ax.set_xlabel("log10(box share)")
    ax.set_ylabel("solidity")
    fig.suptitle("SAM masks inside canopy boxes (auto_draft): distributions used to choose the section 4 thresholds")
    fig.tight_layout()
    fig.savefig(path, dpi=90)
    plt.close(fig)


def filter_(cfg):
    rdir, ldir = run.run_dir(cfg), run.leaf_dir(cfg)
    thr = {**{k: v for k, v in cfg["filter"].items() if not k.startswith("_")}, **kernels.load_json(rdir / "thresholds_chosen.json")["filter"]}
    missing = [k for k, v in thr.items() if v == "from_distribution"]
    if missing:
        raise SystemExit(f"thresholds not chosen: {missing}")
    photos = {p["file_id"]: p for p in kernels.load_json(rdir / "photos.json")["photos"]}
    canopies = kernels.load_json(run.canopy_boxes_path(cfg))["photos"]
    out, queue, canopy_rows = {}, [], {}
    counts = {"keep": 0, "queue": 0, "reject_area": 0, "dropped": 0}
    for path in sorted((ldir / "candidates").glob("*.json")):
        fid = path.stem
        rows = kernels.load_json(path)["rows"]
        rows = leaf_filter.apply_filter(rows, thr, photos[fid]["scale"], tuple(photos[fid]["work_size"]))
        ids = [c["canopy_id"] for c in canopies[fid]["canopies"]]
        verdicts = leaf_filter.canopy_verdicts(rows, ids, thr)
        for r in rows:
            counts[r["verdict"]] += 1
        kept = {}
        for r in rows:
            if r["verdict"] == "keep":
                kept.setdefault(r["canopy_id"], []).append({"mask_id": r["mask_id"], "polygons": r["polygons"], "raw_area_px": r["raw_area_px"],
                                                            "clean_area_px": r["clean_area_px"], "predicted_iou": r["predicted_iou"],
                                                            "stability": r["stability"], "solidity": r["solidity"]})
            elif r["verdict"] == "queue":
                queue.append({"file_id": fid, "canopy_id": r["canopy_id"], "mask_id": r["mask_id"], "reasons": r["reasons"],
                              "closeness": r["closeness"], "predicted_iou": r["predicted_iou"], "stability": r["stability"],
                              "box_share": r["box_share"], "solidity": r["solidity"], "polygons": r.get("polygons")})
        out[fid] = {"kept": kept, "canopy_verdicts": verdicts}
        canopy_rows.update(verdicts)
    queue.sort(key=lambda q: q["closeness"])
    for rank, q in enumerate(queue, start=1):
        q["rank"] = rank
    canopy_queue = sorted(({"canopy_id": cid, **v} for cid, v in canopy_rows.items() if not v["train"]),
                          key=lambda c: (c["rejected_share"] if c["rejected_share"] is not None else 2.0))
    run.write_new(ldir / "leaf_labels_filtered.json", {"run_id": cfg["run_id"], "label_source": run.LABEL_SOURCE, "thresholds": thr,
                                                      "coordinates": "original photo pixels", "photos": out})
    run.write_new(ldir / "review_queue.json", {"label_source": run.LABEL_SOURCE, "ranked_by": "closeness = sum of relative shortfalls (smaller = closer to passing)",
                                              "masks": queue, "canopies": canopy_queue})
    summary = {**counts, "queue_masks": len(queue), "canopies": len(canopy_rows), "canopies_train": sum(v["train"] for v in canopy_rows.values()),
               "canopies_dropped": {r: sum(v["reason"] == r for v in canopy_rows.values()) for r in ("no_kept_leaf", "mostly_rejected")}}
    run.write_new(rdir / "filter_summary.json", summary)
    run.log(cfg, "leaves filter (section 4)", json.dumps(summary))
    print(json.dumps(summary))


def _group_one(job):
    fid, img_path, scale, canopy_leaves = job
    cfg = run.load()
    config = common.load(common.REPO_ROOT / "config" / "config.json")
    lc = config["thresholds"]["leaf_colour"]
    rgb = np.asarray(Image.open(img_path).convert("RGB"))
    rows = []
    for cid, leaves in canopy_leaves.items():
        polys = [[[[x * scale, y * scale] for x, y in p] for p in leaf["polygons"]] for leaf in leaves]
        rows.append({"canopy_id": cid, "file_id": fid, **groups.canopy_features(rgb, polys, lc["pixels"], lc["variegation"], cfg["group"]["bright_lowsat"])})
    return rows


def groups_(cfg):
    rdir, ldir = run.run_dir(cfg), run.leaf_dir(cfg)
    photos = {p["file_id"]: p for p in kernels.load_json(rdir / "photos.json")["photos"]}
    filtered = kernels.load_json(ldir / "leaf_labels_filtered.json")["photos"]
    canopies = kernels.load_json(run.canopy_boxes_path(cfg))["photos"]
    jobs = []
    for fid, entry in canopies.items():
        leaves = filtered.get(fid, {}).get("kept", {})
        jobs.append((fid, str(rdir / "kaggle" / "ds_photos" / "images" / f"{fid}.jpg"), photos[fid]["scale"],
                     {c["canopy_id"]: leaves.get(c["canopy_id"], []) for c in entry["canopies"]}))
    rows = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for part in pool.map(_group_one, jobs, chunksize=4):
            rows += part
    grouped = groups.cluster(rows, cfg["group"])
    run.write_new(ldir / "canopy_groups.json", {"label_source": run.LABEL_SOURCE, "group_source": groups.GROUP_SOURCE,
                                               "features": list(groups.FEATURES), "config": cfg["group"], "canopies": grouped})
    _group_plot(grouped, rdir / "group_plot.png")
    counts = {g: sum(r["canopy_group"] == g for r in grouped) for g in ("variegated", "non_variegated", "unknown")}
    counts["unknown_reasons"] = {k: sum(r["group_reason"] == k for r in grouped) for k in ("too_few_leaves", "near_cluster_boundary")}
    run.write_new(rdir / "group_summary.json", counts)
    run.log(cfg, "groups (section 2, auto_colour_cluster)", json.dumps(counts))
    print(json.dumps(counts))


def _group_plot(rows, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    colours = {"variegated": "#d08a00", "non_variegated": "#2e7d32", "unknown": "#8a8a8a"}
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    for g, c in colours.items():
        sel = [r for r in rows if r["canopy_group"] == g and r["pale_share"] is not None]
        axes[0].scatter([r["pale_share"] for r in sel], [r["chroma_median"] for r in sel], s=14, c=c, label=f"{g} ({len(sel)})", alpha=0.8)
        axes[1].hist([r["pale_share"] for r in sel], bins=40, range=(0, max(0.01, max((r["pale_share"] or 0) for r in rows))), color=c, alpha=0.6, label=g)
    axes[0].set_xlabel("pale share (pixels of the pale k-means cluster / measured leaf pixels)")
    axes[0].set_ylabel("median chroma C*")
    axes[0].legend()
    axes[1].set_xlabel("pale share per canopy")
    axes[1].set_ylabel("canopies")
    axes[1].legend()
    fig.suptitle("Automatic canopy groups (auto_colour_cluster, auto_draft) - the owner checks these first")
    fig.tight_layout()
    fig.savefig(path, dpi=90)
    plt.close(fig)


if __name__ == "__main__":
    step = sys.argv[1]
    config_run = run.load()
    {"measure": measure, "filter": filter_, "groups": groups_}[step](config_run)
