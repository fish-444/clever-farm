"""Alocasia organs, phase G4 (decision C39): prepare a trained axial-organ (petiole) model. Prepare only; the owner starts it.

  python -m phone_analysis.organ_g4 prepare   # CONTRACT, folds, dataset manifest, the labels dataset folder, the kernel folder
  python -m phone_analysis.organ_g4 collect <kernel output folder>   # after the owner's run: copy the numbers into runs/<run_id>/

Unit = photo: the owner's G1 lines of all items of a photo are merged (axial = petiole + axial_unknown); the valid
region is the union of the photo's item crops, everything else is ignored. Images: the existing private Kaggle dataset
(work JPGs, long side 2048) and, for photos missing there, work JPGs made with the same recipe that go into the new
private labels dataset (C38 rule 6: the owner approves the upload first). Coordinates in the manifest: work-image pixels
(work = original x scale); the original-photo pixels are kept next to them.
"""

import hashlib
import json
import random
import shutil
from pathlib import Path

from PIL import Image

from phone_analysis import common, organ_depth, organs, preprocess

KERNEL_SRC = common.REPO_ROOT / "phone_analysis" / "kaggle" / "organ_axial_kernel.py"
TOOL_VERSION = "phone_analysis.organ_g4 1.0"


def _cfg(key: str = "g4"):
    cfg = organs.load()
    return cfg, cfg[key]


def out_dir(gc):
    return common.REPO_ROOT / "runs" / gc["run_id"]


def declare(gc) -> None:
    contract = out_dir(gc) / "CONTRACT.md"
    sha = hashlib.sha256(json.dumps([TOOL_VERSION, organs._clean(gc)], sort_keys=True).encode()).hexdigest()
    if not contract.exists():
        organs.write_new(contract, f"""# CONTRACT — {gc['run_id']} (organs G4: axial-organ segmentation, cross-validation of {', '.join(gc.get('kinds', ['baseline', 'cldice']))})

Written before any dataset file, fold or kernel was made. Prompt section 8; decision C39. params_sha256: {sha}. Tool: {TOOL_VERSION}.
Prepared by Claude; the training run is started per C38 rule 8 (owner 2026-11-30: Claude may start training). Until a model is registered in models/registry.json,
axial masks stay human or proposal. Cross-validation numbers are reported as they come; no threshold, no verdict.

{json.dumps(organs._clean(gc), ensure_ascii=False, indent=1)}
""", text=True)
    elif f"params_sha256: {sha}" not in contract.read_text(encoding="utf-8"):
        raise SystemExit(f"{contract} declares other parameters; a change is a new run_id")


def make_work_jpg(src: Path, out: Path, long_side: int, quality: int) -> dict:
    """The same recipe as foliage_draft.images.convert (sRGB, EXIF orientation, LANCZOS, JPEG)."""
    with Image.open(src) as image:
        image.load()
        srgb, info = preprocess.to_srgb(image)
    width, height = srgb.size
    scale = min(1.0, long_side / max(width, height))
    small = srgb if scale == 1.0 else srgb.resize((round(width * scale), round(height * scale)), Image.LANCZOS)
    if out.exists():
        raise SystemExit(f"would overwrite {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    small.save(out, quality=quality)
    return {"orig_size": [width, height], "work_size": list(small.size), "scale": small.size[0] / width, "src_sha256": organ_depth.sha256_file(src),
            "flags": info["flags"]}


def sessions(photos: list[dict], times: dict, gap_min: float) -> dict:
    """{file_id: session}: photos sorted by EXIF time 'YYYY:MM:DD HH:MM:SS', chained while the gap <= gap_min; no time = own session."""
    from datetime import datetime
    timed = sorted((datetime.strptime(times[p["file_id"]], "%Y:%m:%d %H:%M:%S"), p["file_id"]) for p in photos if times.get(p["file_id"]))
    out, last, n = {}, None, 0
    for t, fid in timed:
        if last is None or (t - last).total_seconds() > gap_min * 60:
            n += 1
        out[fid], last = f"s{n}", t
    for p in photos:
        if p["file_id"] not in out:
            n += 1
            out[p["file_id"]] = f"s{n}"
    return out


def assign_folds(photos: list[dict], k: int, seed: int) -> dict:
    """Greedy by line count (largest first, ties shuffled by the seed): each photo to the fold with the fewest lines so far."""
    rng = random.Random(seed)
    groups = {}
    for p in photos:                                     # photos with the same "fold_group" stay together (default: each photo alone)
        groups.setdefault(p.get("fold_group", p["file_id"]), []).append(p)
    order = sorted(groups.values(), key=lambda g: (-sum(p["n_lines"] for p in g), rng.random()))
    load = {f: [0, 0] for f in range(1, k + 1)}          # lines, photos
    out = {}
    for g in order:
        f = min(load, key=lambda f: (load[f][0], load[f][1], f))
        for p in g:
            out[p["file_id"]] = f
        load[f][0] += sum(p["n_lines"] for p in g)
        load[f][1] += len(g)
    return out


def scale_pts(points, origin, s):
    return [[round((x + origin[0]) * s, 2), round((y + origin[1]) * s, 2)] for x, y in points]


def round_items(cfg, gc) -> list[dict]:
    out = list(organs._sample_items(cfg))
    for key in gc.get("include_rounds", []):
        out += organs._json(common.REPO_ROOT / "runs" / cfg[key]["run_id"] / cfg[key].get("sample_file", "sample_r2.json"))["items"]
    return out


def prepare(key: str = "g4") -> dict:
    cfg, gc = _cfg(key)
    declare(gc)
    work = Path(gc["work_dir"])
    ds_dir, k_dir = work / "kaggle" / "ds_labels", work / "kaggle" / "k_train"
    existing = {p["file_id"]: p for p in organs._json(common.REPO_ROOT / gc["photos_dataset"]["photos_json"])["photos"]}
    manifest = organs._manifest(cfg)
    answers = organs.read_answers(cfg)
    by_photo = {}
    for item in round_items(cfg, gc):
        by_photo.setdefault(item["photo_id"], []).append(item)
    photos = []
    for photo_id, items in by_photo.items():
        if photo_id in existing:
            e = existing[photo_id]
            local = work / "existing_work_jpgs" / f"{photo_id}.jpg"
            if not local.exists() and gc.get("reuse_images"):       # the dataset's own source folder (same files, sha256 checked by the kernel)
                local = (common.REPO_ROOT / gc["photos_dataset"]["photos_json"]).parent / f"{photo_id}.jpg"
            if not local.exists():
                raise SystemExit(f"{local} missing: download it from {gc['photos_dataset']['id']} first")
            with Image.open(local) as im:
                if list(im.size) != e["work_size"]:
                    raise SystemExit(f"{local}: size {im.size} differs from photos.json {e['work_size']}")
            info = {"source_dataset": gc["photos_dataset"]["id"], "file": f"{photo_id}.jpg", "sha256": organ_depth.sha256_file(local),
                    "orig_size": e["orig_size"], "work_size": e["work_size"], "scale": e["scale"], "src_sha256": e["src_sha256"]}
        elif gc.get("reuse_images") and (Path(gc["reuse_images"]["dir"]) / "images" / f"{photo_id}.jpg").exists():
            old = organs._json(Path(gc["reuse_images"]["dir"]) / "labels.json")
            prev = next(p for p in old["photos"] if p["file_id"] == photo_id)
            info = {k: prev[k] for k in ("orig_size", "work_size", "scale", "src_sha256", "flags")} | {
                "source_dataset": gc["reuse_images"]["id"], "file": prev["file"], "sha256": organ_depth.sha256_file(Path(gc["reuse_images"]["dir"]) / prev["file"])}
        else:
            target = ds_dir / "images" / f"{photo_id}.jpg"
            made = make_work_jpg(Path(manifest[photo_id]["path"]), target, gc["work_long_side_px"], gc["jpeg_quality"]) if not target.exists() else None
            if made is None:
                with Image.open(target) as im:
                    size = list(im.size)
                with Image.open(manifest[photo_id]["path"]) as raw:
                    raw.load()
                    oriented, conv = preprocess.to_srgb(raw)
                made = {"orig_size": list(oriented.size), "work_size": size, "scale": size[0] / oriented.size[0],
                        "src_sha256": organ_depth.sha256_file(Path(manifest[photo_id]["path"])), "flags": conv["flags"]}
            info = {"source_dataset": gc["labels_dataset"]["id"], "file": f"images/{photo_id}.jpg", "sha256": organ_depth.sha256_file(target), **made}
        s = info["scale"]
        regions, lines, excludes, item_ids, no_petiole = [], [], [], [], []
        for item in items:
            a = answers.get(item["item_id"])
            if not a:
                continue
            crop = a["crop"]
            item_ids.append(item["item_id"])
            regions.append([round(v * s, 2) for v in crop])
            if a.get("status") == "no_petiole_visible":
                no_petiole.append(item["item_id"])
            for ax in a.get("axial", []):
                if len(ax["points"]) >= 2:
                    lines.append({"item_id": item["item_id"], "axial_id": ax["axial_id"], "organ": ax["organ"],
                                  "points_work": scale_pts(ax["points"], crop[:2], s), "width_work": round(ax["width_px"] * s, 2),
                                  "points_photo": scale_pts(ax["points"], crop[:2], 1.0), "width_photo": ax["width_px"]})
            for poly in a.get("exclude") or []:
                excludes.append(scale_pts(poly, crop[:2], s))
        if not item_ids:
            continue
        photos.append({"file_id": photo_id, **info, "items": item_ids, "no_petiole_items": no_petiole, "valid_regions_work_xyxy": regions,
                       "lines": lines, "exclude_work": excludes, "n_lines": len(lines),
                       "scene_group": next(i["scene_group"] for i in items)})
    if gc.get("fold_unit") == "capture_session":
        times = {p["file_id"]: p.get("exif_datetime") for p in organs._json(common.REPO_ROOT / "runs/261123_foliage_leafseg_auto_draft/photos.json")["photos"]}
        sess = sessions(photos, times, gc["session_gap_min"])
        for p in photos:
            p["fold_group"] = sess[p["file_id"]]
    folds = assign_folds(photos, gc["folds"], gc["fold_seed"])
    for p in photos:
        p["fold"] = folds[p["file_id"]]
    doc = {"schema": "homefarm-c-organ-g4-labels-1", "run_id": gc["run_id"], "tool": TOOL_VERSION, "label_source": "human (owner G1 lines)",
           "classes": gc["classes"], "coordinates": "work-image pixels (work = original photo x scale); *_photo = original photo pixels",
           "train": gc["train"], "losses": gc["losses"], "eval": gc["eval"], "folds": gc["folds"], "kinds": gc.get("kinds", ["baseline", "cldice"]), "photos": photos}
    labels = ds_dir / "labels.json"
    if labels.exists():
        old = organs._json(labels)
        if old["photos"] != photos:
            raise SystemExit(f"{labels} exists with other content; a change is a new run_id")
    else:
        organs.write_new(labels, doc)
    meta = ds_dir / "dataset-metadata.json"
    if not meta.exists():
        organs.write_new(meta, {"title": gc["labels_dataset"]["title"], "id": gc["labels_dataset"]["id"], "licenses": [{"name": "other"}]})
    k_dir.mkdir(parents=True, exist_ok=True)
    src = KERNEL_SRC.read_text(encoding="utf-8")
    marker = "\nLABELS_RUN = None\n"
    if src.count(marker) != 1:
        raise SystemExit("kernel source: LABELS_RUN line not found once")
    text = src if key == "g4" else src.replace(marker, f"\nLABELS_RUN = {json.dumps(gc['run_id'])}\n")
    (k_dir / "kernel.py").write_text(text, encoding="utf-8", newline="\n")
    kmeta = k_dir / "kernel-metadata.json"
    kmeta.write_text(json.dumps({"id": gc["kernel"]["id"], "title": gc["kernel"]["id"].split("/")[1], "code_file": "kernel.py", "language": "python",
                                 "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_tpu": False,
                                 "enable_internet": gc["kernel"]["internet"], "dataset_sources": [gc["photos_dataset"]["id"], gc["labels_dataset"]["id"]] + ([gc["reuse_images"]["id"]] if gc.get("reuse_images") else []),
                                 "kernel_sources": [], "competition_sources": [], "model_sources": [], "machine_shape": gc["kernel"]["gpu"]}, indent=1), encoding="utf-8")
    for name, data in (("dataset_manifest.json", {k: v for k, v in doc.items()}), ("folds.json", {"rule": "greedy by line count, photos as the unit", "seed": gc["fold_seed"],
                        "folds": {f: [p["file_id"] for p in photos if p["fold"] == f] for f in range(1, gc["folds"] + 1)},
                        "lines_per_fold": {f: sum(p["n_lines"] for p in photos if p["fold"] == f) for f in range(1, gc["folds"] + 1)}})):
        target = out_dir(gc) / name
        if not target.exists():
            organs.write_new(target, data)
    new_images = sorted((ds_dir / "images").glob("*.jpg")) if (ds_dir / "images").exists() else []
    return {"photos": len(photos), "lines": sum(p["n_lines"] for p in photos), "folds": organs._json(out_dir(gc) / "folds.json")["lines_per_fold"],
            "labels_dataset_dir": ds_dir.as_posix(), "new_photos_to_upload": [p.stem for p in new_images],
            "upload_bytes": sum(p.stat().st_size for p in ds_dir.rglob("*") if p.is_file()), "kernel_dir": k_dir.as_posix()}


def collect(folder: str, key: str = "g4") -> dict:
    """Copy the kernel's numbers (not the weights) into runs/<run_id>/results/; the weights stay outside OneDrive."""
    cfg, gc = _cfg(key)
    src = Path(folder)
    dst = out_dir(gc) / "results"
    copied = []
    for p in sorted(src.rglob("*.json")) + sorted(src.rglob("*.csv")) + sorted(src.rglob("*.log")):
        target = dst / p.relative_to(src)
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, target)
        copied.append(target.relative_to(common.REPO_ROOT).as_posix())
    return {"copied": copied}


def main(argv=None) -> int:
    parser = common.make_parser("organ_g4", "Organs G4: prepare the axial-organ training (the owner starts it).")
    parser.add_argument("step", choices=["prepare", "collect"])
    parser.add_argument("folder", nargs="?")
    parser.add_argument("--block", default="g4", help="config block of config/organs.json (g4, g4cv2)")
    return common.run_cli("organ_g4", parser, lambda a: (common.EXIT_OK, {"step": a.step, **(prepare(a.block) if a.step == "prepare" else collect(a.folder, a.block))}), argv)


if __name__ == "__main__":
    raise SystemExit(main())
