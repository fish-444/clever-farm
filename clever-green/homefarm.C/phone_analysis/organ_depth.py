"""Alocasia organs, phase G2 (decision C39): monocular relative depth on whole photos, sampled on the owner's G1 lines.

  python -m phone_analysis.organ_depth run [--max-photos N]   # one photo at a time on the PC; resumable (done photos are skipped)
  python -m phone_analysis.organ_depth sample                 # depth along each visible petiole line, in its band, in each leaf
  python -m phone_analysis.organ_depth sheet                  # photo + depth preview contact sheets for the owner

Backend: providers/depth.py (Depth Anything V2 Small first, config/organs.json `depth`). The whole photo goes in (scene
context; crops are never inferred separately and stitched). The native float map is saved unchanged under the work dir
with its sha256 and the map back to photo pixels. Values are relative inverse depth (larger = nearer): no unit, not
comparable between photos, not a 3D coordinate. Everything is proposal:depth_anything_v2_small and
model_estimate_unvalidated. At an overlap with a leaf mask, another axial band or an owner exclude region the visible
pixel may belong to the other organ, so it is not used for the line (hidden depth stays unknown).
"""

import csv
import hashlib
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

from phone_analysis import common, occlusion, organ_graph, organs, preprocess
from phone_analysis.providers import depth as backends

TOOL_VERSION = "phone_analysis.organ_depth 1.0"
STATUS = "model_estimate_unvalidated"


def _cfg() -> tuple[dict, dict]:
    cfg = organs.load()
    if "depth" not in cfg:
        raise SystemExit("config/organs.json has no `depth` block")
    return cfg, cfg["depth"]


def provenance(dc: dict) -> str:
    return "proposal:depth_anything_v2_small@" + dc["model"]["revision"][:12]


def out_dir(dc: dict) -> Path:
    return common.REPO_ROOT / "runs" / dc["run_id"]


def work_dir(dc: dict) -> Path:
    return Path(dc["work_dir"])


def params_sha256(dc: dict) -> str:
    return hashlib.sha256(json.dumps([TOOL_VERSION, organs._clean(dc)], sort_keys=True).encode()).hexdigest()


def declare(dc: dict) -> None:
    contract = out_dir(dc) / "CONTRACT.md"
    sha = params_sha256(dc)
    if not contract.exists():
        organs.write_new(contract, f"""# CONTRACT — {dc['run_id']} (organs G2: monocular relative depth, one backend)

Written before any photo was inferred. Prompt CLI_PROMPT_HOMEFARM_C_SINGLE_IMAGE_ORGAN_SKELETON_ATTACHMENT_DEPTH_ALOCASIA_2026-11-29
section 5; decision C39 (answers 2 and 8). params_sha256: {sha}. Tool: {TOOL_VERSION}.
Output: relative inverse depth (larger = nearer), native float at the model's input size, no unit, not comparable between
photos. All values are {provenance(dc)} and {STATUS}. No threshold is declared and no front-back verdict is made here.

{json.dumps(organs._clean(dc), ensure_ascii=False, indent=1)}
""", text=True)
    elif f"params_sha256: {sha}" not in contract.read_text(encoding="utf-8"):
        raise SystemExit(f"{contract} declares other parameters; a change is a new run_id")


def photo_ids(dc: dict) -> list[str]:
    with open(common.REPO_ROOT / dc["photos"]["source_csv"], encoding="utf-8-sig", newline="") as handle:
        return [r["file_id"] for r in csv.DictReader(handle) if r[dc["photos"]["column"]] == dc["photos"]["value"]]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------------------------------------------------------------- agreement between two native maps
def agreement(reference: np.ndarray, other: np.ndarray) -> dict:
    """`other` fitted to `reference` by least squares (scale, shift); a consistency score, not an uncertainty."""
    a, b = reference.ravel().astype(np.float64), other.ravel().astype(np.float64)
    scale, shift = np.linalg.lstsq(np.stack([b, np.ones_like(b)], 1), a, rcond=None)[0]
    resid = a - (scale * b + shift)
    spread = float(np.percentile(a, 95) - np.percentile(a, 5))
    ra, rb = np.argsort(np.argsort(a)), np.argsort(np.argsort(b))
    return {"scale": float(scale), "shift": float(shift), "pearson_after_fit": float(np.corrcoef(a, scale * b + shift)[0, 1]),
            "spearman": float(np.corrcoef(ra, rb)[0, 1]),
            "median_abs_residual_over_p5_p95": float(np.median(np.abs(resid)) / spread) if spread > 0 else None}


def preview(native: np.ndarray) -> Image.Image:
    """Colour preview for eyes only (p1..p99 of this photo, near = warm); never measured."""
    import cv2
    lo, hi = np.percentile(native, [1, 99])
    grey = np.clip((native - lo) / max(hi - lo, 1e-9) * 255, 0, 255).astype(np.uint8)
    return Image.fromarray(cv2.cvtColor(cv2.applyColorMap(grey, cv2.COLORMAP_TURBO), cv2.COLOR_BGR2RGB))


def _save_native(path: Path, native: np.ndarray) -> str:
    if path.exists():
        raise SystemExit(f"would overwrite {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    np.save(path, native)
    return sha256_file(path)


# ---------------------------------------------------------------- run
def run(max_photos: int | None = None) -> dict:
    cfg, dc = _cfg()
    declare(dc)
    manifest = organs._manifest(cfg)
    ids = photo_ids(dc)
    records = out_dir(dc) / "inference"
    todo = [p for p in ids if not (records / f"{p}.json").exists()]
    if max_photos is not None:
        todo = todo[:max_photos]
    if not todo:
        return {"photos": len(ids), "done_now": 0, "waiting": 0}
    from phone_analysis import correct
    main_cfg = common.load(common.REPO_ROOT / "config" / "config.json")
    corr_root = Path(main_cfg["paths"]["correction_work_root"]) / correct.block(main_cfg)["manifest_session"] / correct.corrected_dir(main_cfg)
    backend = backends.make(dc["model"], dc["threads"])
    native_dir, prev_dir = work_dir(dc) / "native", work_dir(dc) / "previews"
    prev_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    for photo in todo:
        source = Path(manifest[photo]["path"])
        with Image.open(source) as raw:
            raw.load()
            srgb, info = preprocess.to_srgb(raw)
        rgb = np.asarray(srgb)
        h_photo, w_photo = rgb.shape[:2]
        native, meta = backend.infer(rgb)
        flipped, meta_flip = backend.infer(np.ascontiguousarray(rgb[:, ::-1]))
        rec = {"photo_id": photo, "run_id": dc["run_id"], "tool": TOOL_VERSION, "provenance": provenance(dc), "status": STATUS,
               "model": {**backend.info, "licence": dc["model"]["licence"]}, "coordinates": "photo x, y = orientation-applied original pixels",
               "map_to_photo": "x = (u + 0.5) * W / w - 0.5, y = (v + 0.5) * H / h - 0.5 (w, h = native width, height)",
               "values": "relative inverse depth, larger = nearer, no unit, not comparable between photos",
               "input": {"path": source.as_posix(), "sha256": sha256_file(source), "photo_wh": [w_photo, h_photo], "to_srgb": info, "image_source": dc["image_source"]},
               "native": {"path": (native_dir / f"{photo}__srgb.npy").as_posix(), "hw": list(native.shape), **meta,
                          "min": float(native.min()), "max": float(native.max()), "p50": float(np.median(native))},
               "flip": {"path": (native_dir / f"{photo}__srgb_hflip.npy").as_posix(), "stored": "as inferred on the mirrored photo (not flipped back)", **meta_flip}}
        rec["native"]["sha256"] = _save_native(native_dir / f"{photo}__srgb.npy", native)
        rec["flip"]["sha256"] = _save_native(native_dir / f"{photo}__srgb_hflip.npy", flipped)
        rec["consistency_horizontal_flip"] = agreement(native, np.fliplr(flipped))
        corrected = corr_root / f"{photo}.png"
        if corrected.is_file():
            corr_rgb, corr_info = correct.load(correct.block(main_cfg)["manifest_session"], photo, "corrected", main_cfg)
            corr_native, meta_corr = backend.infer(corr_rgb)
            rec["corrected"] = {"path": (native_dir / f"{photo}__corrected.npy").as_posix(), "input": Path(corr_info["path"]).as_posix(),
                                "input_sha256": sha256_file(Path(corr_info["path"])), "colour_level": corr_info["colour_level"], **meta_corr,
                                "sha256": _save_native(native_dir / f"{photo}__corrected.npy", corr_native),
                                "agreement_with_srgb": agreement(native, corr_native) if corr_native.shape == native.shape else "shape differs"}
        preview(native).save(prev_dir / f"{photo}.png")
        organs.write_new(records / f"{photo}.json", rec)
        print(json.dumps({"photo": photo, "infer_s": meta["infer_s"], "hw": meta["native_hw"]}), flush=True)
    return {"photos": len(ids), "done_now": len(todo), "waiting": len([p for p in ids if not (records / f"{p}.json").exists()]),
            "load_s": backend.info["load_s"], "elapsed_s": round(time.perf_counter() - started, 1)}


# ---------------------------------------------------------------- sample on the owner's lines
def robust(values: np.ndarray) -> dict:
    if not len(values):
        return {"n": 0}
    p25, p50, p75 = np.percentile(values, [25, 50, 75])
    return {"n": int(len(values)), "median": float(p50), "p25": float(p25), "p75": float(p75),
            "mad": float(np.median(np.abs(values - p50)))}


def native_cells(mask: np.ndarray, origin_xy, photo_wh, native_hw) -> np.ndarray:
    """Unique native cells (flat index) whose nearest-cell centre holds a True mask pixel (mask in crop pixels)."""
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return np.empty(0, int)
    uv = np.rint(backends.photo_to_native(np.stack([xs + origin_xy[0], ys + origin_xy[1]], 1), photo_wh, native_hw)).astype(int)
    h, w = native_hw
    uv[:, 0], uv[:, 1] = np.clip(uv[:, 0], 0, w - 1), np.clip(uv[:, 1], 0, h - 1)
    return np.unique(uv[:, 1] * w + uv[:, 0])


def line_samples(native, photo_wh, crop, a, blocked, sampling) -> dict:
    """One owner line: depth at every `step_px` along it (crop pixels), points on a blocked pixel left out and counted."""
    pts = occlusion.resample(a["points"], sampling["step_px"])
    h, w = blocked["any"].shape
    ij = np.rint(pts).astype(int)
    ij[:, 0], ij[:, 1] = np.clip(ij[:, 0], 0, w - 1), np.clip(ij[:, 1], 0, h - 1)
    reasons = {k: blocked[k][ij[:, 1], ij[:, 0]] for k in ("leaf", "other_axial", "exclude")}
    keep = ~(reasons["leaf"] | reasons["other_axial"] | reasons["exclude"])
    uv = backends.photo_to_native(pts + np.asarray(crop[:2], float), photo_wh, native.shape)
    values = backends.bilinear(native, uv)
    share = np.linspace(0, 1, len(pts))
    parts = []
    n_parts = sampling["profile_parts"]
    for k in range(n_parts):
        sel = keep & (share >= k / n_parts) & ((share < (k + 1) / n_parts) if k < n_parts - 1 else (share <= 1))
        parts.append({"part": k + 1, "from_share": k / n_parts, "to_share": (k + 1) / n_parts, **robust(values[sel])})
    cells = np.unique(np.rint(uv[keep]).astype(int) @ np.array([1, native.shape[1]])) if keep.any() else np.empty(0)
    return {"points": int(len(pts)), "points_used": int(keep.sum()), "native_cells_used": int(len(cells)),
            "left_out": {k: int(v.sum()) for k, v in reasons.items()}, "along_line": robust(values[keep]),
            "profile_base_to_blade": parts}


def item_samples(native, photo_wh, item, answer, leaf_parts, sampling) -> dict:
    crop = item["crop"]
    shape = (crop[3] - crop[1], crop[2] - crop[0])
    leaf = organ_graph.polygon_mask(shape, [q for p in leaf_parts for q in p["polygons"]]) if sampling["exclude_inside_leaf_masks"] else np.zeros(shape, bool)
    exclude = organ_graph.polygon_mask(shape, answer.get("exclude") or []) if sampling["exclude_inside_owner_exclude"] else np.zeros(shape, bool)
    bands = [organ_graph.line_mask(shape, a["points"], a["width_px"]) for a in answer.get("axial", [])]
    count = np.zeros(shape, np.uint8)
    for b in bands:
        count += b
    flat = native.ravel()
    lines = []
    for a, band in zip(answer.get("axial", []), bands):
        other = (count - band) > 0 if sampling["exclude_inside_other_axial"] else np.zeros(shape, bool)
        blocked = {"leaf": leaf, "other_axial": other, "exclude": exclude, "any": leaf | other | exclude}
        region = band & ~blocked["any"]
        cells = native_cells(region, crop[:2], photo_wh, native.shape)
        lines.append({"axial_id": a["axial_id"], "organ": a["organ"], "width_px": a["width_px"], "owner_whole_visible": bool(a.get("whole_visible")),
                      "owner_group": a.get("group_id"), "centreline": line_samples(native, photo_wh, crop, a, blocked, sampling),
                      "band_region": {"native_cells": int(len(cells)), **robust(flat[cells])},
                      "band_pixels_left_out": int((band & blocked["any"]).sum())})
    any_band = count > 0
    leaves = []
    for p in leaf_parts:
        m = organ_graph.polygon_mask(shape, p["polygons"]) & ~any_band
        cells = native_cells(m, crop[:2], photo_wh, native.shape)
        leaves.append({"leaf_id": p["leaf_id"], "native_cells": int(len(cells)), **robust(flat[cells])})
    return {"lines": lines, "leaves": leaves, "leaf_masks_available": bool(leaf_parts)}


def sample() -> dict:
    cfg, dc = _cfg()
    declare(dc)
    answers = organs.read_answers(cfg)
    rows, missing, cache = [], [], {}
    for item in organs._sample_items(cfg):
        answer = answers.get(item["item_id"])
        if not answer or answer.get("status") != "labelled" or not answer.get("axial"):
            continue
        rec_path = out_dir(dc) / "inference" / f"{item['photo_id']}.json"
        if not rec_path.exists():
            missing.append(item["item_id"])
            continue
        rec = organs._json(rec_path)
        native_path = Path(rec["native"]["path"])
        if sha256_file(native_path) != rec["native"]["sha256"]:
            raise SystemExit(f"{native_path} changed since it was written")
        native = np.load(native_path)
        if item["kind"] == "whole_photo":
            item = {**item, "crop": [0, 0, *rec["input"]["photo_wh"]]}
        parts = organs.leaf_parts(cfg, item, cache)
        flat_sorted = np.sort(native.ravel())
        found = item_samples(native, rec["input"]["photo_wh"], item, answer, parts, dc["sampling"])
        for stats in [l["centreline"]["along_line"] for l in found["lines"]] + found["leaves"]:
            if stats.get("n"):
                stats["photo_percentile_of_median"] = float(np.searchsorted(flat_sorted, stats["median"]) / len(flat_sorted) * 100)
        rows.append({"item_id": item["item_id"], "photo_id": item["photo_id"], "answer_saved_at": answer["saved_at"], **found})
    n_lines = sum(len(r["lines"]) for r in rows)
    no_sample = [f"{r['item_id']}|{l['axial_id']}" for r in rows for l in r["lines"] if not l["centreline"]["points_used"]]
    doc = {"run_id": dc["run_id"], "tool": TOOL_VERSION, "provenance": provenance(dc), "status": STATUS,
           "values": "relative inverse depth, larger = nearer; raw native values are comparable only inside one photo; photo_percentile_of_median = normalised within the photo",
           "coordinates": "owner lines in item (crop) pixels; photo = crop origin + item", "sampling": dc["sampling"], "items": rows}
    key = organs._key8(json.dumps(sorted((r["item_id"], r["answer_saved_at"]) for r in rows)))
    target = out_dir(dc) / f"samples_{key}.json"
    if not target.exists():
        organs.write_new(target, doc)
    return {"items": len(rows), "lines": n_lines, "lines_without_any_usable_point": no_sample, "items_waiting_for_depth": missing,
            "file": target.relative_to(common.REPO_ROOT).as_posix()}


# ---------------------------------------------------------------- contact sheets
def sheet(per_sheet: int = 25, tile_h: int = 220) -> dict:
    cfg, dc = _cfg()
    manifest = organs._manifest(cfg)
    ids = [p for p in photo_ids(dc) if (out_dir(dc) / "inference" / f"{p}.json").exists()]
    from PIL import ImageDraw
    made = []
    for s in range(0, len(ids), per_sheet):
        tiles = []
        for photo in ids[s:s + per_sheet]:
            with Image.open(manifest[photo]["path"]) as raw:
                raw.draft("RGB", (tile_h * 4, tile_h * 4))
                srgb, _ = preprocess.to_srgb(raw)
            ph = srgb.resize((max(1, round(srgb.width * tile_h / srgb.height)), tile_h))
            dp = Image.open(work_dir(dc) / "previews" / f"{photo}.png").resize(ph.size)
            pair = Image.new("RGB", (ph.width * 2 + 6, tile_h + 18), "white")
            pair.paste(ph, (0, 18)); pair.paste(dp, (ph.width + 6, 18))
            ImageDraw.Draw(pair).text((4, 3), f"{photo}  (depth: warm = nearer, per-photo scale)", fill="black")
            tiles.append(pair)
        cols = 5
        cw = max(t.width for t in tiles)
        rows = (len(tiles) + cols - 1) // cols
        out = Image.new("RGB", (cols * (cw + 8), rows * (tile_h + 26)), "white")
        for i, t in enumerate(tiles):
            out.paste(t, ((i % cols) * (cw + 8), (i // cols) * (tile_h + 26)))
        target = out_dir(dc) / f"depth_sheet_{s // per_sheet + 1:02d}.jpg"
        if target.exists():
            target = target.with_name(target.stem + f"_{time.strftime('%H%M%S')}.jpg")
        out.save(target, quality=85)
        made.append(target.relative_to(common.REPO_ROOT).as_posix())
    return {"photos": len(ids), "sheets": made}


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser("organ_depth", "Organs G2: monocular relative depth (proposal, unvalidated).")
    parser.add_argument("step", choices=["run", "sample", "sheet"])
    parser.add_argument("--max-photos", type=int, default=None)

    def go(args):
        result = run(args.max_photos) if args.step == "run" else sample() if args.step == "sample" else sheet()
        return common.EXIT_OK, {"step": args.step, **result}
    return common.run_cli("organ_depth", parser, go, argv)


if __name__ == "__main__":
    raise SystemExit(main())
