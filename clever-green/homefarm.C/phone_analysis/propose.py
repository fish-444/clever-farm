"""Write label proposals for one task and one source (a phone session or a Roboflow export).

A proposal is a model's guess for a human to check on the label page. It is never a result
(COMMON rule 2) and is never written into `human/` (rule 3).

Tasks:
- `tomato_boxes`: no model yet (the trained detector comes after Step 4). Boxes of a Roboflow export
  (`truss`, `canopy`) are carried over; a phone photo starts empty and the owner draws.
- `tomato_leaf_check`: `h2_tomato` masks. The canopy boxes the owner saved on the `tomato_boxes`
  page are read (never written) so that the centre-plant rule can run.
- `foliage_leaf_mask`: `sam_box_prompt` on the exported Roboflow leaf boxes (canopy boxes and the
  leaf stage are carried over); `sam_auto` for a photo without boxes. With `--masks-from <dir>` the
  automatic masks are read from a Kaggle run (`kaggle_sam_auto`) instead of being made on this PC.

Output per photo, in `<source>/proposals/<task>/`: `<stem>.json` and the overlay `<stem>.png`.
An existing proposal is kept unless `--force`.
Exit codes: 0 ok; 1 at least one photo failed (the others are written); 4 bad config or source.

Use: python -m phone_analysis.propose --config config/config.json --task <task> --source <session or export>
         [--provider demo] [--limit N] [--force]
"""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from phone_analysis import centre_plant, common, labels, masks, overlay, providers, scope, sources
from phone_analysis.common import EXIT_BAD_CONFIG, EXIT_GATE_FAILED, EXIT_OK, ToolError
from phone_analysis.providers.sam import file_sha256 as sam_sha256

TOOL = "propose"
TASKS = {"tomato_boxes": "tomato", "tomato_leaf_check": "tomato", "foliage_leaf_mask": "foliage"}
SCHEMA = "proposal-1"
EXTRA_KEYS = ("origin", "roboflow_class", "roboflow_annotation_id", "sam_score", "m1_instances_merged", "region", "human_id")


def human_key(photo: dict) -> str:
    """File name (without .json) of a photo's human answer, the same for every task."""
    return f"{photo['source_id']}__{photo['stem']}"


def saved_canopies(config: dict, photo: dict, task: str = "tomato_boxes") -> list[dict]:
    """Canopy boxes the owner saved on a label page for this photo (`tomato_boxes`, or `foliage_leaf_mask`
    for the foliage canopies). Read only. Each keeps the id it has in the human answer (`human_id`)."""
    path = labels.human_dir(config, task) / f"{human_key(photo)}.json"
    if not path.is_file():
        return []
    answer = json.loads(path.read_text(encoding="utf-8"))
    return [{**centre_plant.as_box("canopy", o["box"]), "conf": None, "origin": f"human_{task}", "human_id": o["id"]}
            for o in answer.get("objects", []) if o.get("cls") == "canopy" and o.get("verdict") != "reject"]


def crop_box(canopy: dict, size: tuple[int, int]) -> tuple[int, int, int, int]:
    """The whole-pixel crop of a canopy box inside the image."""
    return (max(0, int(canopy["x1"])), max(0, int(canopy["y1"])), min(size[0], int(canopy["x2"]) + 1), min(size[1], int(canopy["y2"]) + 1))


def shifted(out: dict, dx: float, dy: float) -> tuple[list, list]:
    """A provider output made on a crop, moved back into photo coordinates. -> (boxes, masks)."""
    boxes = [{**b, "x1": b["x1"] + dx, "x2": b["x2"] + dx, "y1": b["y1"] + dy, "y2": b["y2"] + dy} for b in out["boxes"]]
    moved = [None if m is None else [[[x + dx, y + dy] for x, y in polygon] for polygon in m] for m in out["masks"]]
    return boxes, moved


def located_canopies(config: dict, photo: dict) -> list[dict]:
    """Canopy boxes of this photo from `paths.canopy_boxes_json` (written by `locate_crops`), if any.

    They come from the Roboflow `canopy seg` crops located in the original photo: human-drawn outlines
    whose position was found by template matching, so they are proposals for the owner to check.
    """
    path = common.repo_path(config["paths"]["canopy_boxes_json"])
    if not path.is_file():
        return []
    entries = json.loads(path.read_text(encoding="utf-8")).get("photos", {}).get(photo["stem"].lower(), [])
    return [{**centre_plant.as_box("canopy", e["box"]), "conf": e["match_score"], "origin": "roboflow_canopy_seg_located",
             "roboflow_class": e["roboflow_class"]} for e in entries]


def masks_from_file(masks_dir: Path, photo: dict, image, region: str | None = None) -> tuple[dict, dict]:
    """SAM automatic masks made on Kaggle (`kaggle_sam_auto`) instead of on this PC, for one photo, or for
    one canopy box of it (`region` = the canopy's id; the file is then `<stem>__<region>.json`). The
    polygons are already in photo coordinates."""
    name = photo["stem"] if region is None else f"{photo['stem']}__{region}"
    hits = sorted(masks_dir.rglob(f"{name}.json"))
    if not hits:
        raise ValueError(f"no mask file {name}.json under {masks_dir}")
    doc = json.loads(hits[0].read_text(encoding="utf-8"))
    if doc.get("schema") != "sam-auto-masks-1":
        raise ValueError(f"{hits[0].name} is not a sam-auto-masks-1 file")
    if doc["raw_sha256"] != sam_sha256(photo["path"]) or doc["img_size"] != list(image.size):
        raise ValueError(f"{hits[0].name} was made from another file than {photo['path'].name}")
    run_info = hits[0].parent.parent / "run_info.json"
    info = json.loads(run_info.read_text(encoding="utf-8")) if run_info.is_file() else {}
    boxes, polygons = [], []
    for item in doc["masks"]:
        x1, y1, x2, y2 = masks.polygons_box(item["polygons"])
        boxes.append({"cls": "leaf", "conf": item["predicted_iou"], "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                      "area": (x2 - x1) * (y2 - y1), "origin": "sam_auto"})
        polygons.append(item["polygons"])
    provider = {"name": "sam_auto", "model": info.get("model_name"), "public_untuned": True,
                "weights_sha256": info.get("checkpoint_sha256"), "ran_on": "kaggle", "pack_id": doc["pack_id"],
                "device": info.get("gpu") or info.get("device"), "seconds_on_kaggle": doc["seconds"]}
    return {"boxes": boxes, "masks": polygons, "img_size": image.size}, provider


def detect(task: str, photo: dict, image, config: dict, get_provider, masks_dir: Path | None = None) -> tuple[dict, dict]:
    """-> (provider output, provider description) for one photo."""
    labels = photo["labels"] or []
    if task == "tomato_boxes":
        boxes = [b for b in labels if b["cls"] in ("truss", "canopy")]
        return ({"boxes": boxes, "masks": [None] * len(boxes), "img_size": image.size},
                {"name": "none", "model": "no model yet; exported boxes carried over" if boxes else "no model yet"})
    if task == "tomato_leaf_check":
        provider = get_provider("h2_tomato")
        out = provider.detect(image)
        canopies = saved_canopies(config, photo)
        out = {"boxes": canopies + out["boxes"], "masks": [None] * len(canopies) + out["masks"], "img_size": out["img_size"]}
    else:  # foliage_leaf_mask
        if any(b["cls"] != "canopy" for b in labels):  # Roboflow leaf boxes: one mask per box
            provider = get_provider("sam_box_prompt")
            return provider.detect(image, labels), {"name": provider.name, **provider.info}
        # no leaf boxes (the owner's phone photos): SAM automatic masks inside each canopy box the owner has
        # saved on the label page (addendum C2). Until a photo has such boxes, SAM runs on the whole photo and
        # the located / exported canopy boxes are only carried along as proposals.
        human = saved_canopies(config, photo, "foliage_leaf_mask")
        boxes, found, described = [], [], None
        for canopy in human or [None]:
            left, top, right, bottom = (0, 0, *image.size) if canopy is None else crop_box(canopy, image.size)
            region = None if canopy is None else canopy["human_id"]
            if masks_dir is not None:
                part, described = masks_from_file(masks_dir, photo, image, region)
                part_boxes, part_masks = part["boxes"], part["masks"]
            else:
                provider = get_provider("sam_auto")
                part_boxes, part_masks = shifted(provider.detect(image.crop((left, top, right, bottom))), left, top)
                described = {"name": provider.name, **provider.info}
            for box, mask in zip(part_boxes, part_masks):
                if canopy is None or box["cls"] != "canopy":  # inside a human canopy box only leaves are proposed
                    boxes.append({**box, "region": region})
                    found.append(mask)
        canopies = human or ([b for b in labels if b["cls"] == "canopy"] + located_canopies(config, photo))
        described["regions"] = "per_canopy_box" if human else "whole_photo_no_human_canopy"
        return {"boxes": canopies + boxes, "masks": [None] * len(canopies) + found, "img_size": image.size}, described
    return out, {"name": provider.name, **provider.info}


def to_objects(out: dict) -> list[dict]:
    objects = []
    for k, (box, polygons) in enumerate(zip(out["boxes"], out["masks"])):
        given = [box["x1"], box["y1"], box["x2"], box["y2"]]
        obj = {"id": f"o{k + 1:03d}", "cls": box["cls"], "stage": box.get("stage"),
               "box": [round(v, 1) for v in (masks.polygons_box(polygons) if polygons else given)],
               "polygons": [[[round(x, 1), round(y, 1)] for x, y in p] for p in polygons] if polygons else None,
               "score": box.get("conf")}
        if box.get("origin") == "roboflow_box" and box["cls"] != "canopy":
            obj["prompt_box"] = [round(v, 1) for v in given]
        obj.update({key: box[key] for key in EXTRA_KEYS if key in box})
        objects.append(obj)
    return objects


def build(task: str, photo: dict, config: dict, get_provider, masks_dir: Path | None = None,
          mode_override: str | None = None) -> tuple[dict, object]:
    """The proposal document of one photo, and the image it was made from."""
    image = common.read_image(photo["path"])
    start = time.time()
    out, provider = detect(task, photo, image, config, get_provider, masks_dir)
    objects = to_objects(out)
    params = {k: v for k, v in config["thresholds"]["centre_plant"].items() if not k.startswith("_")}
    mode, mode_source = scope.analysis_mode(config, photo.get("photo_class"), mode_override)
    chosen = centre_plant.select(objects, image.size, params, image, mode)
    for obj, decision in zip(objects, chosen["decisions"]):
        obj["centre_plant"] = {"kept": decision["kept"], "reason": decision["reason"], "is_centre": decision["is_centre"],
                               "canopy_id": None if decision["canopy"] is None else objects[decision["canopy"]]["id"]}
    doc = {
        "schema": SCHEMA, "task": task, "kind": "model_proposal",
        "note": "a proposal for a human to check; never a result, never human truth; pixels only, uncorrected colour",
        "key": human_key(photo),
        "source": {"kind": photo["source_kind"], "id": photo["source_id"], "photo_id": photo["photo_id"],
                   "image": photo["path"].relative_to(photo["source_dir"]).as_posix(), "roboflow": photo["roboflow"]},
        "photo": {k: photo[k] for k in ("plant_id", "crop", "group", "cultivar", "date_time", "tray_pos", "source_tag",
                                        "photo_class", "view", "tray_id", "tray_group")},
        "img_size": list(image.size),
        "provider": {**provider, "seconds": round(time.time() - start, 1)},
        "centre_plant": {"canopy_id": None if chosen["canopy"] is None else objects[chosen["canopy"]]["id"],
                         "flag": chosen["flag"], "mode": chosen["mode"], "mode_source": mode_source, "params": params},
        "objects": objects,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    return doc, image


def run(args: argparse.Namespace) -> tuple[int, dict]:
    config = common.load(args.config)
    kind, folder, photos = sources.photos_of(config, args.source)
    crop = TASKS[args.task]
    photos = [p for p in photos if p["crop"] in (None, crop)]  # a Roboflow image has no crop: the owner picks the export
    if args.limit:
        photos = photos[:args.limit]
    out_dir = folder / "proposals" / args.task
    cache: dict = {}

    def get_provider(name: str):
        name = args.provider or name
        if name not in cache:
            cache[name] = providers.get(name, config)
        return cache[name]

    written, kept, failed, seconds, no_canopy, used = [], [], [], [], 0, set()
    for photo in photos:
        target = out_dir / f"{photo['stem']}.json"
        if photo["path"] is None:
            failed.append({"photo_id": photo["photo_id"], "reason": photo["missing"]})
            continue
        if target.is_file() and not args.force:
            kept.append(photo["photo_id"])
            continue
        try:
            doc, image = build(args.task, photo, config, get_provider, args.masks_from, args.mode)
        except ToolError:
            raise
        except Exception as exc:  # one bad photo must not lose the others; the reason is reported
            failed.append({"photo_id": photo["photo_id"], "reason": f"{type(exc).__name__}: {exc}"})
            continue
        out_dir.mkdir(parents=True, exist_ok=True)
        common.write_json(target, doc)
        overlay.draw(image, doc["objects"], config["overlay"]["max_side_px"]).save(target.with_suffix(".png"))
        written.append(photo["photo_id"])
        seconds.append(doc["provider"]["seconds"])
        no_canopy += doc["centre_plant"]["flag"] is not None
        used.add(doc["provider"]["name"])
    result = {"task": args.task, "source_kind": kind, "source": folder.as_posix(), "photos": len(photos),
              "written": len(written), "kept_existing": len(kept), "failed": failed, "providers": sorted(used),
              "seconds_per_photo": {"mean": round(sum(seconds) / len(seconds), 1), "max": max(seconds)} if seconds else None,
              "no_canopy_all_counted": no_canopy, "proposals_dir": out_dir.as_posix()}
    if not photos:
        raise ToolError(EXIT_BAD_CONFIG, f"no {crop} photos in {folder}", **result)
    if failed:
        return EXIT_GATE_FAILED, {"error": f"{len(failed)} photo(s) failed", **result}
    return EXIT_OK, result


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser(TOOL, "Write label proposals for one task and one source.")
    parser.add_argument("--task", required=True, choices=sorted(TASKS))
    parser.add_argument("--source", required=True, help="phone session or Roboflow export: a folder or its id")
    parser.add_argument("--provider", choices=providers.NAMES, help="override the task's provider (demo: synthetic)")
    parser.add_argument("--limit", type=int, help="only the first N photos")
    parser.add_argument("--mode", choices=centre_plant.MODES, help="analysis scope; overrides analysis.dev_override and mode_by_class")
    parser.add_argument("--masks-from", type=Path,
                        help="foliage_leaf_mask: read SAM automatic masks made on Kaggle from this folder")
    parser.add_argument("--force", action="store_true", help="rewrite proposals that already exist")
    return common.run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
