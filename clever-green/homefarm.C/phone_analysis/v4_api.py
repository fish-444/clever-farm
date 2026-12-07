"""Run the owner's Roboflow model tomato_top_nonboard v4 on the photos of one phone session and save
its outputs as model proposals (truss addendum 2026-11-25, decision C35).

Nothing here is human truth and nothing is written into data/labels/. Existing files are never
overwritten: a photo whose merged file already exists is skipped, so an interrupted run can go on.

Two modes:
  whole  one call per photo: the photo file is sent as it is (the API resizes it as in training);
  tiles  the photo is cut into overlapping tiles, one call per tile, boxes are mapped back to
         full-photo pixels, boxes cut by an inner tile border are dropped, duplicates are merged.

Written under --out (default <session>/proposals/v4_api):
  raw/<photo>__<tile>.json   the API response of one call, unchanged
  <photo>.json               every class, full-photo pixels, confidence, tile id, model, request time
  <photo>.png                overlay, truss boxes only, with confidence
  manifest.json              model, settings, call count, sha256 of every photo sent

The API key is read from the environment variable named in the settings and from nowhere else. It is
never printed, logged or written. The run folder must already hold CONTRACT.md.

Use: python -m phone_analysis.v4_api --config config/config.json --settings config/truss_v4_api.json
         --session tomato_tray_2026-10 --run runs/<run_id> --mode whole|tiles [--photo <photo_id>] [--out <dir>] [--dry-run]
"""

import argparse
import base64
import hashlib
import io
import json
import os
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

from phone_analysis import common, sources
from phone_analysis.common import EXIT_BAD_CONFIG, EXIT_GATE_FAILED, EXIT_OK, EXIT_UNREACHABLE, ToolError

TOOL = "v4_api"
SCHEMA = "v4-api-1"
NOTE = "a model proposal (Roboflow tomato_top_nonboard v4 prediction); never a result, never human truth; pixels only"


# ---------------------------------------------------------------- geometry
def tile_starts(size: int, tile: int, overlap: int) -> list[int]:
    """Start offsets of tiles covering [0, size): step tile - overlap, the last tile flush with the end."""
    if size <= tile:
        return [0]
    step = tile - overlap
    if step <= 0:
        raise ToolError(EXIT_BAD_CONFIG, "tiles.overlap_px must be smaller than tiles.tile_px")
    starts = list(range(0, size - tile, step))
    return starts + [size - tile]


def tiles_of(width: int, height: int, tile: int, overlap: int) -> list[dict]:
    return [{"id": f"r{r}c{c}", "x0": x0, "y0": y0, "w": min(tile, width), "h": min(tile, height)}
            for r, y0 in enumerate(tile_starts(height, tile, overlap))
            for c, x0 in enumerate(tile_starts(width, tile, overlap))]


def to_photo_boxes(response: dict, tile: dict) -> list[dict]:
    """The predictions of one response as boxes in full-photo pixels. The API reports centre x, y and
    width, height in the pixels of the image it says it received; that size is scaled to the tile's."""
    reported = response.get("image") or {}
    sx = tile["w"] / float(reported.get("width") or tile["w"])
    sy = tile["h"] / float(reported.get("height") or tile["h"])
    boxes = []
    for p in response.get("predictions", []):
        cx, cy, w, h = p["x"] * sx, p["y"] * sy, p["width"] * sx, p["height"] * sy
        boxes.append({"cls": p["class"], "confidence": float(p["confidence"]), "tile_id": tile["id"],
                      "detection_id": p.get("detection_id"),
                      "box": [round(tile["x0"] + cx - w / 2, 1), round(tile["y0"] + cy - h / 2, 1),
                              round(tile["x0"] + cx + w / 2, 1), round(tile["y0"] + cy + h / 2, 1)]})
    return boxes


def cut_by_inner_border(obj: dict, tile: dict, width: int, height: int, margin: float) -> bool:
    """True when the box touches a border of its tile that is not also the photo's border."""
    x0, y0, x1, y1 = obj["box"]
    tx0, ty0, tx1, ty1 = tile["x0"], tile["y0"], tile["x0"] + tile["w"], tile["y0"] + tile["h"]
    return ((x0 <= tx0 + margin and tx0 > 0) or (y0 <= ty0 + margin and ty0 > 0)
            or (x1 >= tx1 - margin and tx1 < width) or (y1 >= ty1 - margin and ty1 < height))


def iou(a: list[float], b: list[float]) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def merge(objects: list[dict], nms_iou: float) -> list[dict]:
    """Greedy NMS per class, highest confidence first; only boxes from different tiles are merged."""
    kept: list[dict] = []
    for obj in sorted(objects, key=lambda o: -o["confidence"]):
        if not any(k["cls"] == obj["cls"] and k["tile_id"] != obj["tile_id"] and iou(k["box"], obj["box"]) > nms_iou for k in kept):
            kept.append(obj)
    return kept


# ---------------------------------------------------------------- API
def http_sender(settings: dict, key: str):
    """-> send(image_bytes) -> raw response bytes. Errors never carry the key."""
    import requests

    url, req = settings["model"]["endpoint"], settings["request"]

    def send(image_bytes: bytes) -> bytes:
        last = "no attempt"
        for attempt in range(req["retries"] + 1):
            try:
                r = requests.post(url, params={"api_key": key, "confidence": req["confidence_percent"]},
                                  data=base64.b64encode(image_bytes),
                                  headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=req["timeout_s"])
                if r.status_code == 200:
                    return r.content
                last = f"HTTP {r.status_code}: {r.text[:300]}"
                if r.status_code in (401, 403, 404):   # key, proxy or model id: retrying does not help
                    break
            except requests.RequestException as exc:
                last = f"{type(exc).__name__}: {exc}"
            time.sleep(2 * (attempt + 1))
        raise ToolError(EXIT_UNREACHABLE, "Roboflow API call failed: " + last.replace(key, "<key>"))

    return send


def tile_bytes(image: Image.Image, tile: dict, quality: int) -> bytes:
    crop = image.crop((tile["x0"], tile["y0"], tile["x0"] + tile["w"], tile["y0"] + tile["h"])).convert("RGB")
    buffer = io.BytesIO()
    crop.save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


# ---------------------------------------------------------------- one photo
def process_photo(path: Path, out: Path, settings: dict, mode: str, send) -> dict:
    """Call the API for one photo and write its raw responses, merged file and overlay. -> summary."""
    key = path.stem
    image = common.read_image(path)
    width, height = image.size
    cfg = settings["tiles"]
    if mode == "whole":
        tiles = [{"id": "whole", "x0": 0, "y0": 0, "w": width, "h": height}]
    else:
        tiles = tiles_of(width, height, cfg["tile_px"], cfg["overlap_px"])
    (out / "raw").mkdir(parents=True, exist_ok=True)

    found, dropped_cut, tile_log = [], 0, []
    for tile in tiles:
        payload = path.read_bytes() if mode == "whole" else tile_bytes(image, tile, cfg["jpeg_quality"])
        requested_at = datetime.now().astimezone().isoformat(timespec="seconds")
        raw = send(payload)
        (out / "raw" / f"{key}__{tile['id']}.json").write_bytes(raw)
        boxes = to_photo_boxes(json.loads(raw), tile)
        if mode == "tiles":
            whole = [b for b in boxes if not cut_by_inner_border(b, tile, width, height, cfg["edge_margin_px"])]
            dropped_cut += len(boxes) - len(whole)
            boxes = whole
        found += boxes
        tile_log.append({**tile, "requested_at": requested_at, "predictions": len(boxes)})
    objects = merge(found, cfg["merge_nms_iou"]) if mode == "tiles" else found
    objects = [{"id": f"v4_{i:03d}", **o} for i, o in enumerate(sorted(objects, key=lambda o: -o["confidence"]))]

    model = settings["model"]
    doc = {"schema": SCHEMA, "kind": "model_proposal", "note": NOTE, "photo_id": path.name, "img_size": [width, height],
           "model": {"id": f"{model['workspace']}/{model['project']}", "version": model["version"], "endpoint": model["endpoint"]},
           "mode": mode, "request": settings["request"], "tiles_settings": cfg if mode == "tiles" else None,
           "calls": len(tiles), "tiles": tile_log, "dropped_cut_by_tile_border": dropped_cut,
           "merged_duplicates": len(found) - len(objects),
           "class_counts": dict(sorted(Counter(o["cls"] for o in objects).items())), "objects": objects}
    common.write_json(out / f"{key}.json", doc)
    draw_overlay(image, objects, settings["overlay"]).save(out / f"{key}.png")
    return {"photo_id": path.name, "calls": len(tiles), "class_counts": doc["class_counts"],
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def draw_overlay(image: Image.Image, objects: list[dict], cfg: dict) -> Image.Image:
    scale = min(1.0, cfg["max_side_px"] / max(image.size))
    canvas = image.convert("RGB").resize((round(image.width * scale), round(image.height * scale)))
    draw = ImageDraw.Draw(canvas)
    for o in objects:
        if o["cls"] != cfg["cls"]:
            continue
        x0, y0, x1, y1 = (v * scale for v in o["box"])
        draw.rectangle([x0, y0, x1, y1], outline=(255, 70, 200), width=3)
        draw.text((x0 + 2, max(0, y0 - 12)), f"{o['confidence']:.2f}", fill=(255, 255, 0))
    return canvas


# ---------------------------------------------------------------- run
def photo_paths(session: Path, only: list[str] | None) -> list[Path]:
    photos = sources.phone_photos(session)            # photos.csv rows with the file found in raw/
    if only:
        missing = [p for p in only if p not in {ph["photo_id"] for ph in photos}]
        if missing:
            raise ToolError(EXIT_BAD_CONFIG, f"not in photos.csv: {missing}")
        photos = [ph for ph in photos if ph["photo_id"] in only]
    absent = [ph["photo_id"] for ph in photos if not ph["path"]]
    if absent:
        raise ToolError(EXIT_BAD_CONFIG, f"photo files missing in raw/: {absent[:5]}")
    return [Path(ph["path"]) for ph in photos]


def planned_calls(paths: list[Path], settings: dict, mode: str) -> int:
    if mode == "whole":
        return len(paths)
    cfg = settings["tiles"]
    total = 0
    for path in paths:
        with Image.open(path) as im:
            total += len(tiles_of(*im.size, cfg["tile_px"], cfg["overlap_px"]))
    return total


def run(args: argparse.Namespace, send=None) -> tuple[int, dict]:
    config = common.load(args.config)
    settings = json.loads(common.repo_path(args.settings).read_text(encoding="utf-8"))
    session = common.repo_path(config["paths"]["phone_root"]) / args.session
    if not (session / "photos.csv").is_file():
        raise ToolError(EXIT_BAD_CONFIG, f"no photos.csv in session {args.session}")
    run_dir = common.repo_path(args.run)
    if not (run_dir / "CONTRACT.md").is_file():
        raise ToolError(EXIT_BAD_CONFIG, f"{run_dir.as_posix()}/CONTRACT.md is missing; write the contract before calling the API")
    out = common.repo_path(args.out) if args.out else session / "proposals" / "v4_api"
    if "human" in out.parts:
        raise ToolError(EXIT_BAD_CONFIG, "v4 outputs are proposals and never go into a human label folder")

    paths = photo_paths(session, args.photo)
    todo = [p for p in paths if not (out / f"{p.stem}.json").exists()]
    calls = planned_calls(todo, settings, args.mode)
    plan = {"session": args.session, "mode": args.mode, "out": out.as_posix(), "photos": len(paths),
            "photos_already_done": len(paths) - len(todo), "planned_calls": calls}
    if args.dry_run:
        return EXIT_OK, {**plan, "dry_run": True}

    if send is None:
        key = os.environ.get(settings["key_env"], "").strip()
        if not key:
            raise ToolError(EXIT_BAD_CONFIG, f"environment variable {settings['key_env']} is not set; no API call was made")
        send = http_sender(settings, key)

    done, error = [], None
    try:
        for path in todo:
            done.append(process_photo(path, out, settings, args.mode, send))
    except ToolError as exc:           # keep what was saved; the manifest says where it stopped
        error = str(exc)
    if done:
        manifest_path = out / "manifest.json"
        runs = json.loads(manifest_path.read_text(encoding="utf-8"))["runs"] if manifest_path.exists() else []
        runs.append({"date": datetime.now().astimezone().isoformat(timespec="seconds"), "mode": args.mode,
                     "model": settings["model"], "request": settings["request"],
                     "tiles_settings": settings["tiles"] if args.mode == "tiles" else None,
                     "calls": sum(d["calls"] for d in done), "photos": done, "stopped_on_error": error})
        common.write_json(manifest_path, {"schema": SCHEMA, "note": NOTE, "session": args.session, "runs": runs})
    totals = Counter()
    for d in done:
        totals.update(d["class_counts"])
    result = {**plan, "calls_made": sum(d["calls"] for d in done), "photos_done_now": len(done),
              "class_counts": dict(sorted(totals.items()))}
    if error:
        return EXIT_GATE_FAILED if done else EXIT_UNREACHABLE, {**result, "error": error}
    return EXIT_OK, result


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser(TOOL, "Save the Roboflow v4 model's predictions on one session as proposals.")
    parser.add_argument("--settings", type=Path, default=Path("config/truss_v4_api.json"))
    parser.add_argument("--session", required=True)
    parser.add_argument("--run", required=True, help="run folder holding CONTRACT.md")
    parser.add_argument("--mode", required=True, choices=("whole", "tiles"))
    parser.add_argument("--photo", action="append", help="only this photo_id (repeatable); default: every photo of the session")
    parser.add_argument("--out", help="output folder; default <session>/proposals/v4_api")
    parser.add_argument("--dry-run", action="store_true", help="print the number of API calls and stop")
    return common.run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
