"""Reference-free colour correction: the third image branch (decision C38, prompt of 2026-11-28).

  python -m phone_analysis.correct --config config/config.json --session <id> [--photo <id> ...] [--photo-list <json>]

Branches (docs/data_formats.md):
- measurement: `<work>/<session>/srgb/<photo>.png`, EXIF orientation + profile -> sRGB, nothing else (`uncorrected`);
- model copy: `segcopy.make`, in memory, never measured;
- corrected (this module): `<work>/<session>/corrected/<photo>.png` + `<photo>.correction.json`,
  `colour_level = corrected_reference_free_v1`.

`<work>` is `paths.correction_work_root` (outside OneDrive by owner decision). The corrected image is an ESTIMATE made
from the photo itself: no marker, colour checker or board is read. It is not "true" or "calibrated" colour. It is a
derived, rebuildable file; the uncorrected sRGB image is never changed and nothing reads the corrected image unless
it asks for it (`load(..., source="corrected")`).

The correction is global and invertible, one gain per channel in linear RGB:
1. white balance: the illuminant is estimated in linear RGB (sRGB curve undone) by one of ESTIMATORS; the channel
   gains are illuminant_G / illuminant_c, so the green gain is 1; each gain is held inside the declared limits;
2. exposure: ONE scalar gain that brings the median linear luminance (after white balance) of the valid pixels of the
   whole image to the declared target, held inside its limits and lowered when it would newly clip more than the
   declared share of pixels;
3. the sRGB curve is applied again. No local operator (CLAHE, regional gamma) is used.
Same pixel grid as the sRGB working image: no resize, no crop. Coordinates stay x, y of the orientation-applied image.

Valid pixels (both estimates): not clipped (any channel >= clip_high), not near-black (every channel <= clip_low),
not very dark (HSV value <= dark_v_max). The `background_*` estimators also leave out every pixel inside a canopy box
of the photo, so that leaves do not vote; with no box, or with less background than `background_min_share`, they use
the whole image and say so (`fallback_whole_image`).
"""

import csv
import hashlib
import json
import os
from pathlib import Path

import numpy as np
from PIL import Image

from phone_analysis import common, preprocess

COLOUR_LEVEL = "corrected_reference_free_v1"
UNCORRECTED = "uncorrected"
TOOL_VERSION = "phone_analysis.correct 1.0"
ESTIMATORS = ("none", "grey_world", "shades_of_grey", "background_grey_world", "background_shades_of_grey")
LUMA = np.array([0.2126729, 0.7151522, 0.0721750])  # Y row of the sRGB -> XYZ matrix (linear RGB weights)
_V = np.arange(256) / 255.0
LINEAR_OF_8BIT = np.where(_V <= 0.04045, _V / 12.92, ((_V + 0.055) / 1.055) ** 2.4)  # IEC 61966-2-1
CLIP_LINEAR = ((254.5 / 255 + 0.055) / 1.055) ** 2.4  # a linear value from here on is stored as 255
CSV_COLUMNS = ("session_id", "photo_id", "colour_level", "run_id", "estimator", "pixel_set", "pixel_count", "pixel_share",
               "illuminant_r", "illuminant_g", "illuminant_b", "wb_gain_r", "wb_gain_g", "wb_gain_b", "exposure_method",
               "luminance_median_before", "exposure_pixel_count", "exposure_gain", "total_gain_r", "total_gain_g", "total_gain_b",
               "flags", "clipped_high_share_before", "clipped_high_share_after", "new_clipped_share", "width", "height",
               "srgb_sha256", "raw_sha256", "params_sha256", "tool_version", "corrected_png")


# ---------------------------------------------------------------- pixel maths
def encode(linear: np.ndarray) -> np.ndarray:
    """Linear RGB in [0, 1] (values outside are clipped) -> uint8 sRGB."""
    c = np.clip(np.asarray(linear, np.float64), 0.0, 1.0)
    return np.rint(np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055) * 255).astype(np.uint8)


def apply_gains(rgb: np.ndarray, gains) -> np.ndarray:
    """uint8 sRGB (..., 3) -> uint8 sRGB with each channel multiplied by its gain in linear RGB (clipped at 0 / 255)."""
    out = np.empty_like(rgb)
    for c in range(3):
        out[..., c] = encode(LINEAR_OF_8BIT * float(gains[c]))[rgb[..., c]]
    return out


def invert(corrected: np.ndarray, metadata: dict) -> np.ndarray:
    """A corrected image -> the uncorrected sRGB pixels, within rounding where the correction did not clip."""
    return apply_gains(corrected, metadata["inverse"]["gains_linear_rgb"])


def valid_pixels(rgb: np.ndarray, pixels: dict) -> np.ndarray:
    """H x W bool: pixels that may vote in the estimates (see the module text)."""
    high = rgb.max(axis=2)
    return ~((high >= pixels["clip_high"]) | (high <= pixels["clip_low"]) | (high / 255.0 <= pixels["dark_v_max"]))


def background_mask(shape: tuple[int, int], boxes) -> np.ndarray:
    """H x W bool, True outside every canopy box ([x1, y1, x2, y2] in photo pixels, x right, y down)."""
    out = np.ones(shape, bool)
    for x1, y1, x2, y2 in boxes:
        out[max(0, int(np.floor(y1))):int(np.ceil(y2)), max(0, int(np.floor(x1))):int(np.ceil(x2))] = False
    return out


def illuminant(rgb: np.ndarray, keep: np.ndarray, p: float) -> np.ndarray | None:
    """Minkowski-norm mean of the kept pixels in linear RGB (p = 1: grey world). None when no pixel is kept."""
    n = int(keep.sum())
    if n == 0:
        return None
    weights = keep.ravel().astype(np.float64)
    counts = np.stack([np.bincount(rgb[..., c].ravel(), weights=weights, minlength=256) for c in range(3)])
    return ((counts * LINEAR_OF_8BIT ** p).sum(axis=1) / n) ** (1.0 / p)


def _limit(value: float, low: float, high: float) -> tuple[float, bool]:
    held = min(max(value, low), high)
    return held, held != value


def estimate(rgb: np.ndarray, cfg: dict, boxes=None, estimator: str | None = None) -> dict:
    """The gains of one photo. rgb: H x W x 3 uint8 sRGB working image; cfg: the config `correction` block;
    boxes: canopy boxes of the photo or None. -> the measured part of the metadata (no file facts)."""
    wb, ex, px = cfg["white_balance"], cfg["exposure"], cfg["pixels"]
    name = estimator or wb["estimator"]
    if name not in ESTIMATORS:
        raise common.ToolError(common.EXIT_BAD_CONFIG, f"unknown estimator {name!r}; one of {ESTIMATORS}")
    total = rgb.shape[0] * rgb.shape[1]
    valid = valid_pixels(rgb, px)
    flags, keep, pixel_set = [], valid, "whole_image"
    if name.startswith("background_"):
        if not boxes:
            flags.append("fallback_whole_image")
        else:
            background = valid & background_mask(rgb.shape[:2], boxes)
            if background.sum() / total < wb["background_min_share"]:
                flags += ["fallback_whole_image", "background_too_small"]
            else:
                keep, pixel_set = background, "background"
    gains, light = np.ones(3), None
    if name != "none":
        light = illuminant(rgb, keep, float(wb["shades_of_grey_p"]) if name.endswith("shades_of_grey") else 1.0)
        if light is None or light.min() <= 0:
            flags.append("no_valid_pixel")
            light = None
        else:
            for c in (0, 2):
                gains[c], limited = _limit(light[1] / light[c], wb["gain_min"], wb["gain_max"])
                if limited and "wb_gain_limited" not in flags:
                    flags.append("wb_gain_limited")
    planes = [(LINEAR_OF_8BIT * gains[c]).astype(np.float32)[rgb[..., c]] for c in range(3)]
    exposure, median = 1.0, None
    if ex["method"] == "median_luminance" and valid.any():
        median = float(np.median((planes[0] * LUMA[0] + planes[1] * LUMA[1] + planes[2] * LUMA[2])[valid]))
        exposure, limited = _limit(ex["target"] / median, ex["gain_min"], ex["gain_max"])
        if limited:
            flags.append("exposure_gain_limited")
    was_clipped = (rgb == 255).any(axis=2)
    candidates = np.maximum(np.maximum(planes[0], planes[1]), planes[2])[~was_clipped]
    allowed = int(ex["max_new_clipped_share"] * total)
    if len(candidates) > allowed:
        kth = float(np.partition(candidates, len(candidates) - allowed - 1)[len(candidates) - allowed - 1])
        ceiling = CLIP_LINEAR / kth * (1 - 1e-4) if kth > 0 else np.inf  # the largest gain that keeps new clipping under the share
        if exposure > ceiling:
            exposure = max(ceiling, ex["gain_min"])
            flags.append("exposure_reduced_to_avoid_clipping")
    total_gains = gains * exposure
    new_clipped = float(((candidates * exposure) >= CLIP_LINEAR).sum() / total)
    if new_clipped > ex["max_new_clipped_share"]:
        flags.append("clipping_share_exceeded")
    return {"estimator": name, "pixel_set": pixel_set, "pixel_count": int(keep.sum()), "pixel_share": float(keep.sum() / total),
            "illuminant_linear_rgb": None if light is None else [float(v) for v in light],
            "wb_gains": [float(v) for v in gains], "wb_gains_note": "normalised so that the green gain is 1, before the exposure step",
            "exposure_method": ex["method"], "exposure_pixel_set": "whole_image", "exposure_pixel_count": int(valid.sum()),
            "luminance_median_before": median, "exposure_gain": float(exposure), "total_gains": [float(v) for v in total_gains],
            "flags": flags, "clipped_high_share_before": float(was_clipped.sum() / total), "new_clipped_share": new_clipped,
            "width": int(rgb.shape[1]), "height": int(rgb.shape[0])}


def correct_array(rgb: np.ndarray, cfg: dict, boxes=None, estimator: str | None = None) -> tuple[np.ndarray, dict]:
    """-> (corrected uint8 image on the same pixel grid, metadata without the file facts)."""
    meta = estimate(rgb, cfg, boxes, estimator)
    out = apply_gains(rgb, meta["total_gains"])
    clipped = (out == 255).any(axis=2)
    meta["clipped_high_share_after"] = float(clipped.mean())
    meta["new_clipped_share"] = float((clipped & ~(rgb == 255).any(axis=2)).mean())  # counted on the stored 8-bit values
    meta["inverse"] = {"space": "linear RGB (sRGB primaries, IEC 61966-2-1 curve undone)",
                       "rule": "uncorrected_linear = corrected_linear * gains_linear_rgb, per channel; then the sRGB curve",
                       "gains_linear_rgb": [1.0 / g for g in meta["total_gains"]],
                       "exact_where": "the correction did not clip; otherwise within 8-bit rounding"}
    meta["colour_level"] = COLOUR_LEVEL
    return out, meta


# ---------------------------------------------------------------- parameters, paths, sources
def block(config: dict) -> dict:
    if "correction" not in config:
        raise common.ToolError(common.EXIT_BAD_CONFIG, "the config has no `correction` block")
    return config["correction"]


def params_sha256(cfg: dict) -> str:
    clean = lambda d: {k: v for k, v in d.items() if not k.startswith("_")}
    declared = [TOOL_VERSION, clean(cfg["white_balance"]), clean(cfg["pixels"]), clean(cfg["exposure"]), cfg["canopy_sources"]]
    return hashlib.sha256(json.dumps(declared, sort_keys=True).encode()).hexdigest()


def work_root(config: dict) -> Path:
    paths = config["paths"]
    if "correction_work_root" not in paths:
        raise common.ToolError(common.EXIT_BAD_CONFIG, "paths.correction_work_root is not set")
    return common.repo_path(paths["correction_work_root"])


def stem_of(photo_id: str) -> str:
    return Path(photo_id).stem


def srgb_png(config: dict, session: str, photo_id: str) -> Path:
    return work_root(config) / session / "srgb" / f"{stem_of(photo_id)}.png"


def corrected_png(config: dict, session: str, photo_id: str) -> Path:
    return work_root(config) / session / corrected_dir(config) / f"{stem_of(photo_id)}.png"


def corrected_dir(config: dict) -> str:
    """Folder name of this run's corrected images under <work>/<session>/ (`correction.corrected_dir`; v1 used "corrected").
    Each run has its own folder, so a new run never overwrites another run's files."""
    return block(config).get("corrected_dir", "corrected")


def metadata_json(config: dict, session: str, photo_id: str) -> Path:
    return corrected_png(config, session, photo_id).with_suffix(".correction.json")


def photo_sources(config: dict, session: str) -> dict:
    """{photo_id: source file} of a session. The pseudo-session `correction.manifest_session` is the owner-confirmed
    sort manifest (photo_id = file_id, videos left out); any other id is a folder of `paths.phone_root`."""
    if session == block(config)["manifest_session"]:
        with open(common.repo_path(config["paths"]["sort_manifest_csv"]), encoding="utf-8-sig", newline="") as handle:
            return {r["file_id"]: Path(r["path"]) for r in csv.DictReader(handle) if r["class"] != "excluded_video"}
    folder = common.repo_path(config["paths"]["phone_root"]) / session
    if not (folder / "photos.csv").is_file():
        raise common.ToolError(common.EXIT_BAD_CONFIG, f"no session {session!r}: {folder / 'photos.csv'} is missing")
    with open(folder / "photos.csv", encoding="utf-8-sig", newline="") as handle:
        return {r["photo_id"]: folder / "raw" / r["photo_id"] for r in csv.DictReader(handle)}


def canopy_boxes(config: dict, session: str) -> dict:
    """{photo stem or id: [[x1, y1, x2, y2], ...]} from `correction.canopy_sources[session]`; {} when none is declared."""
    source = block(config)["canopy_sources"].get(session)
    if not source:
        return {}
    photos = json.loads(common.repo_path(source).read_text(encoding="utf-8"))["photos"]
    return {key: [c["box"] for c in value.get("canopies", [])] for key, value in photos.items()}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _save_png(image: Image.Image, target: Path, level: int) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".partial")
    image.save(partial, format="PNG", compress_level=level)
    os.replace(partial, target)


def ensure_srgb(config: dict, session: str, photo_id: str, source: Path) -> Path:
    """The uncorrected sRGB working PNG; made with `preprocess.to_srgb` when it does not exist, never rewritten."""
    target = srgb_png(config, session, photo_id)
    if not target.is_file():
        if not Path(source).is_file():
            raise common.ToolError(common.EXIT_GATE_FAILED, f"photo not found: {source}")
        with Image.open(source) as image:
            image.load()
            srgb, _ = preprocess.to_srgb(image)
        _save_png(srgb, target, int(config["preprocess"]["png_compress_level"]))
    return target


# ---------------------------------------------------------------- one place to pick the image source
def load(session: str, photo: str, source: str = "srgb", config: dict | None = None) -> tuple[np.ndarray, dict]:
    """The image a tool measures and what it is. source: "srgb" (uncorrected) or "corrected".

    -> (H x W x 3 uint8, {"colour_level", "source", "path", "metadata"}). A missing corrected image is an error: this
    never falls back to the other source. Write the returned `colour_level` into every output row."""
    config = config or common.load(common.REPO_ROOT / "config" / "config.json")
    if source == "srgb":
        path, level, metadata = srgb_png(config, session, photo), UNCORRECTED, None
        if not path.is_file():
            path = ensure_srgb(config, session, photo, photo_sources(config, session).get(photo, Path("")))
    elif source == "corrected":
        path, level = corrected_png(config, session, photo), COLOUR_LEVEL
        if not path.is_file() or not metadata_json(config, session, photo).is_file():
            raise common.ToolError(common.EXIT_GATE_FAILED, f"no corrected image for {session}/{photo}; run phone_analysis.correct first")
        metadata = json.loads(metadata_json(config, session, photo).read_text(encoding="utf-8"))
    else:
        raise common.ToolError(common.EXIT_BAD_CONFIG, f"image source {source!r}: use 'srgb' or 'corrected'")
    return preprocess.read_rgb(path), {"colour_level": level, "source": source, "path": str(path), "metadata": metadata}


# ---------------------------------------------------------------- the tool
def contract_text(config: dict) -> str:
    cfg = block(config)
    show = lambda name: json.dumps({k: v for k, v in cfg[name].items() if not k.startswith("_")}, ensure_ascii=False, indent=1)
    return f"""# CONTRACT — {cfg['run_id']} (reference-free RGB and brightness correction)

Written before any image was corrected. Prompt: CLI_PROMPT_HOMEFARM_C_CORRECTION_RGB_BRIGHTNESS_REFERENCE_FREE_2026-11-28;
decision C38 (docs/decisions.md). params_sha256: {params_sha256(cfg)}
Tool: {TOOL_VERSION}. colour_level of the output: {COLOUR_LEVEL} (an estimate from the photo itself; not true or
calibrated colour). No marker, colour checker or board is read by the correction.

## White balance (linear RGB; gains normalised so that green = 1)
{show('white_balance')}

Estimators implemented: {', '.join(ESTIMATORS)}.
{cfg.get('default_note', 'The default above was chosen by the owner before any score was seen and is not changed after the validation; another default is a new run.')}

## Pixels that vote (white balance and exposure)
{show('pixels')}

## Exposure (one scalar gain; statistic over the valid pixels of the WHOLE image, after white balance)
{show('exposure')}

No local contrast operator. Same pixel grid as the sRGB working image.

## Canopy boxes for the background estimators (session -> file); a session not listed has none -> fallback_whole_image
{json.dumps(cfg['canopy_sources'], ensure_ascii=False, indent=1)}

## Plan (sessions, counts)
{show('plan')}

## Validation, declared before it runs (values and photos; none is tuned on the scores)
{show('validation')}

Work images: {config['paths']['correction_work_root']}/<session>/srgb/ and /<session>/{corrected_dir(config)}/ (outside OneDrive; rebuildable, not truth).
Table: {config['paths']['photo_correction_csv']} (one row per corrected photo).
The uncorrected sRGB image, every existing table and the plant-state run are not changed.
"""


def declare(config: dict) -> Path:
    """Write the run's CONTRACT.md, or check that the one there declares these parameters."""
    cfg = block(config)
    contract = common.repo_path(config["paths"]["runs_root"]) / cfg["run_id"] / "CONTRACT.md"
    if not contract.exists():
        contract.parent.mkdir(parents=True, exist_ok=True)
        contract.write_text(contract_text(config), encoding="utf-8", newline="\n")
    elif f"params_sha256: {params_sha256(cfg)}" not in contract.read_text(encoding="utf-8"):
        raise common.ToolError(common.EXIT_BAD_CONFIG, f"{contract} declares other parameters; a change is a new run_id")
    return contract


def correct_photo(config: dict, session: str, photo_id: str, source: Path, boxes, force: bool = False) -> dict:
    """Make (or reuse) the corrected PNG and its metadata of one photo. -> the metadata."""
    cfg = block(config)
    sha = params_sha256(cfg)
    srgb = ensure_srgb(config, session, photo_id, source)
    srgb_sha = sha256(srgb)
    target, meta_path = corrected_png(config, session, photo_id), metadata_json(config, session, photo_id)
    if target.is_file() and meta_path.is_file() and not force:
        old = json.loads(meta_path.read_text(encoding="utf-8"))
        if old["params_sha256"] == sha and old["srgb_sha256"] == srgb_sha:
            return {**old, "reused": True}
        raise common.ToolError(common.EXIT_GATE_FAILED, f"{target} was made with other parameters or another source; use --force to rebuild it")
    out, measured = correct_array(preprocess.read_rgb(srgb), cfg, boxes)
    meta = {"schema": "photo-correction-1", "session_id": session, "photo_id": photo_id, "run_id": cfg["run_id"], "tool_version": TOOL_VERSION,
            "params_sha256": sha,
            "params": {k: {a: b for a, b in cfg[k].items() if not a.startswith("_")} for k in ("white_balance", "pixels", "exposure")},
            **measured, "coordinates": "x, y pixels of the orientation-applied image; same grid as the sRGB working image",
            "source_srgb_png": str(srgb), "srgb_sha256": srgb_sha, "raw_sha256": sha256(source) if Path(source).is_file() else None,
            "corrected_png": str(target)}
    _save_png(Image.fromarray(out), target, int(config["preprocess"]["png_compress_level"]))
    common.write_json(meta_path, meta)
    return meta


def csv_row(meta: dict) -> dict:
    light = meta["illuminant_linear_rgb"] or [None] * 3
    values = {**meta, "flags": ";".join(meta["flags"]), **{f"illuminant_{c}": v for c, v in zip("rgb", light)},
              **{f"wb_gain_{c}": v for c, v in zip("rgb", meta["wb_gains"])}, **{f"total_gain_{c}": v for c, v in zip("rgb", meta["total_gains"])}}
    return {c: "" if values.get(c) is None else values[c] for c in CSV_COLUMNS}


def append_rows(target: Path, rows: list[dict]) -> int:
    """Add rows to photo_correction.csv; a row already there (session, photo, parameters) is left as it is."""
    key = lambda r: (r["session_id"], r["photo_id"], r["params_sha256"])
    seen = set()
    if target.is_file():
        with open(target, encoding="utf-8", newline="") as handle:
            seen = {key(r) for r in csv.DictReader(handle)}
    new = [r for r in rows if key(r) not in seen]
    target.parent.mkdir(parents=True, exist_ok=True)
    fresh = not target.is_file() or target.stat().st_size == 0
    with open(target, "a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, CSV_COLUMNS, lineterminator="\n")
        if fresh:
            writer.writeheader()
        writer.writerows(new)
    return len(new)


def run(args) -> tuple[int, dict]:
    config = common.load(args.config)
    cfg = block(config)
    sources = photo_sources(config, args.session)
    wanted = list(args.photo or [])
    if args.photo_list:
        wanted += json.loads(Path(args.photo_list).read_text(encoding="utf-8"))
    wanted = list(dict.fromkeys(wanted)) or sorted(sources)
    unknown = [p for p in wanted if p not in sources]
    if unknown:
        raise common.ToolError(common.EXIT_BAD_CONFIG, f"not in session {args.session}: {unknown[:5]}", unknown=len(unknown))
    contract = declare(config)  # before any image is corrected
    boxes = canopy_boxes(config, args.session)
    done, failed = [], []
    for photo_id in wanted:
        try:
            done.append(correct_photo(config, args.session, photo_id, sources[photo_id], boxes.get(photo_id) or boxes.get(stem_of(photo_id)), args.force))
        except common.ToolError as exc:
            failed.append({"photo_id": photo_id, "error": str(exc)})
    added = append_rows(common.repo_path(config["paths"]["photo_correction_csv"]), [csv_row(m) for m in done])
    flags = {}
    for meta in done:
        for flag in meta["flags"]:
            flags[flag] = flags.get(flag, 0) + 1
    result = {"session": args.session, "run_id": cfg["run_id"], "colour_level": COLOUR_LEVEL, "estimator": cfg["white_balance"]["estimator"],
              "photos": len(wanted), "corrected": len(done), "reused": sum(bool(m.get("reused")) for m in done), "failed": failed, "flags": flags,
              "csv_rows_added": added, "params_sha256": params_sha256(cfg), "contract": str(contract), "work_root": str(work_root(config))}
    return (common.EXIT_GATE_FAILED if failed else common.EXIT_OK), result


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser("correct", "Reference-free white balance and exposure: the corrected image branch.")
    parser.add_argument("--session", required=True, help="a session of paths.phone_root, or the manifest pseudo-session")
    parser.add_argument("--photo", nargs="*", help="photo ids; default: every photo of the session")
    parser.add_argument("--photo-list", help="a JSON file holding a list of photo ids")
    parser.add_argument("--force", action="store_true", help="rebuild a corrected image made with other parameters")
    return common.run_cli("correct", parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
