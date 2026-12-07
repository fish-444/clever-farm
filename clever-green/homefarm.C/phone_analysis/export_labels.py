"""Export the human answers of one task to COCO and YOLO files (training input for Step 4).

Reads `data/labels/<task>/human/` (never writes there) and writes `data/labels/<task>/export/`:

    export/<subset>/coco.json
    export/<subset>/yolo/labels/<key>.txt, yolo/images.txt, yolo/classes.txt
    export/summary.json

Subsets: `all` for the tomato tasks; `variegated` and `non_variegated` for `foliage_leaf_mask`
(one model per group, decision C6). Only photos marked done are exported.
**Group gate:** a foliage mask whose plant has no group is not exported; it is counted in
`waiting_for_group`.
Images are not copied: `images.txt` and the COCO `file_name` hold their paths.
Classes: `tomato_boxes` truss 0, canopy 1 (boxes). `tomato_leaf_check` leaflet 0; COCO holds every
judged mask with its verdict, YOLO only the `whole_leaflet` ones. `foliage_leaf_mask` leaf 0,
canopy 1 (the canopy box as a 4-point polygon, so that Step 4 can keep or drop it).
YOLO-seg takes one polygon per object: the largest part is written, and masks with several parts
are counted in `multi_part`.

Use: python -m phone_analysis.export_labels --config config/config.json --task <task>
"""

import argparse
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path

from phone_analysis import common, labels, masks, scope
from phone_analysis.common import EXIT_OK

TOOL = "export_labels"
CLASSES = {"tomato_boxes": ["truss", "canopy"], "tomato_leaf_check": ["leaflet"], "foliage_leaf_mask": ["leaf", "canopy"]}
YOLO_VERDICTS = {"tomato_leaf_check": {"whole_leaflet"}}  # other tasks: every usable object


def image_path(config: dict, answer: dict) -> Path:
    root = config["paths"]["phone_root" if answer["source"]["kind"] == "phone" else "roboflow_root"]
    return common.repo_path(root) / answer["source"]["id"] / answer["source"]["image"]


def shown(path: Path) -> str:
    """Repo-relative when the file is inside the repo, absolute otherwise."""
    try:
        return path.resolve().relative_to(common.REPO_ROOT).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def yolo_line(obj: dict, cls_id: int, size: tuple[int, int], boxes_only: bool) -> str:
    width, height = size
    x1, y1, x2, y2 = obj["box"]
    if boxes_only:
        values = [(x1 + x2) / 2 / width, (y1 + y2) / 2 / height, (x2 - x1) / width, (y2 - y1) / height]
    else:
        polygon = (max(obj["polygons"], key=masks.polygon_area) if obj.get("polygons")
                   else [[x1, y1], [x2, y1], [x2, y2], [x1, y2]])
        values = [v for x, y in polygon for v in (x / width, y / height)]
    return " ".join([str(cls_id)] + [f"{min(max(v, 0.0), 1.0):.6f}" for v in values])


def export(config: dict, task: str, mode_override: str | None = None) -> dict:
    params = {k: v for k, v in config["thresholds"]["centre_plant"].items() if not k.startswith("_")}
    classes = CLASSES[task]
    subsets = list(labels.GROUPS) if task == "foliage_leaf_mask" else ["all"]
    answers = labels.load(config, task)
    done = [a for a in answers if a.get("done")]
    cocos = {s: {"info": {"description": f"homefarm.C {task} / {s}: human answers; pixels only, uncorrected colour",
                          "date_created": datetime.now().astimezone().isoformat(timespec="seconds")},
                 "images": [], "annotations": [], "categories": [{"id": i, "name": c} for i, c in enumerate(classes)]}
             for s in subsets}
    yolo: dict = {s: [] for s in subsets}  # (key, image path, lines)
    counts: dict = {s: Counter() for s in subsets}
    waiting = {"masks": 0, "photos": 0, "canopies": 0}
    totals = Counter(photos=len(answers), photos_done=len(done), photos_not_done=len(answers) - len(done))
    verdicts: Counter = Counter()

    for answer in done:
        size = tuple(answer["img_size"])
        resolved = labels.usable(answer, params, scope.analysis_mode(config, answer["photo"].get("photo_class"), mode_override)[0])
        totals["unjudged"] += resolved["unjudged"]
        totals["excluded_by_verdict"] += resolved["excluded"]
        path = image_path(config, answer)
        missing = [o for o in resolved["objects"] if task == "foliage_leaf_mask" and o["group"] is None]
        waiting["masks"] += len(missing)
        waiting["photos"] += bool(missing)
        waiting["canopies"] += sum(1 for c in resolved["canopies"] if task == "foliage_leaf_mask" and c["group"] is None)
        for subset in subsets:
            mine = [o for o in resolved["canopies"] + resolved["objects"]
                    if o["cls"] in classes and (subset == "all" or o["group"] == subset)]
            if not mine and not (subset == "all" and task == "tomato_boxes" and answer.get("no_truss_visible")):
                continue
            coco = cocos[subset]
            image_id = len(coco["images"]) + 1
            coco["images"].append({"id": image_id, "file_name": shown(path), "width": size[0], "height": size[1],
                                   "key": answer["key"], "source": answer["source"], "plant_id": answer["photo"].get("plant_id"),
                                   "date_time": answer["photo"].get("date_time"),
                                   "no_truss_visible": answer.get("no_truss_visible", False),
                                   "centre_plant_flag": resolved["centre_plant_flag"]})
            lines = []
            for obj in mine:
                cls_id = classes.index(obj["cls"])
                x1, y1, x2, y2 = obj["box"]
                polygons = obj.get("polygons") or []
                coco["annotations"].append({
                    "id": len(coco["annotations"]) + 1, "image_id": image_id, "category_id": cls_id, "iscrowd": 0,
                    "bbox": [x1, y1, x2 - x1, y2 - y1],
                    "area": sum(masks.polygon_area(p) for p in polygons) if polygons else (x2 - x1) * (y2 - y1),
                    "segmentation": [[v for point in p for v in point] for p in polygons],
                    "attributes": {"object_id": obj["id"], "verdict": obj.get("verdict"), "stage": obj.get("stage"),
                                   "group": obj["group"], "canopy_group": obj["group"] if task == "foliage_leaf_mask" else None,
                                   "group_source": obj.get("group_source"), "from_proposal": obj.get("from_proposal"),
                                   "canopy_id": obj["centre_plant"]["canopy_id"], "is_centre": obj["centre_plant"]["is_centre"],
                                   "centre_plant_kept": obj["centre_plant"]["kept"],
                                   "centre_plant_reason": obj["centre_plant"]["reason"]}})
                counts[subset][obj["cls"]] += 1
                verdicts[obj.get("verdict")] += obj["cls"] != "canopy"
                counts[subset]["multi_part"] += len(polygons) > 1
                if obj.get("verdict") in YOLO_VERDICTS.get(task, {obj.get("verdict")}) or obj["cls"] == "canopy":
                    lines.append(yolo_line(obj, cls_id, size, boxes_only=task == "tomato_boxes"))
            yolo[subset].append((answer["key"], shown(path), lines))
            counts[subset]["photos"] += 1

    out_root = labels.human_dir(config, task).parent / "export"
    if out_root.exists():
        shutil.rmtree(out_root)  # regenerated from human/ every time; never the human folder itself
    for subset in subsets:
        folder = out_root / subset
        (folder / "yolo" / "labels").mkdir(parents=True)
        common.write_json(folder / "coco.json", cocos[subset])
        for key, _, lines in yolo[subset]:
            (folder / "yolo" / "labels" / f"{key}.txt").write_text("".join(line + "\n" for line in lines), encoding="utf-8", newline="\n")
        (folder / "yolo" / "images.txt").write_text("".join(f"{key}\t{image}\n" for key, image, _ in yolo[subset]), encoding="utf-8", newline="\n")
        (folder / "yolo" / "classes.txt").write_text("".join(c + "\n" for c in classes), encoding="utf-8", newline="\n")
    summary = {"task": task, "export_dir": out_root.as_posix(), **totals,
               "subsets": {s: dict(counts[s]) for s in subsets}, "verdicts": {str(k): v for k, v in verdicts.items()},
               "waiting_for_group": waiting if task == "foliage_leaf_mask" else None,
               "canopy_groups": labels.group_counts(config) if task == "foliage_leaf_mask" else None,
               "note": "human answers, not model output; pixels only, uncorrected colour; centre_plant_* is computed "
                       "from the human canopy boxes without the focus filter"}
    common.write_json(out_root / "summary.json", summary)
    return summary


def run(args: argparse.Namespace) -> tuple[int, dict]:
    return EXIT_OK, export(common.load(args.config), args.task, args.mode)


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser(TOOL, "Export human answers to COCO and YOLO files.")
    parser.add_argument("--task", required=True, choices=sorted(CLASSES))
    parser.add_argument("--mode", choices=("all_canopies", "centre_only"), help="analysis scope for the centre_plant_* attributes")
    return common.run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
