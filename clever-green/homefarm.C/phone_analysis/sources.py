"""Where photos come from: a phone session (Step 1) or a Roboflow dataset exported by hand.

Both give the same record per photo, so that proposals, pages and exports treat them alike:

    {"source_kind": "phone" | "roboflow", "source_id", "source_dir", "photo_id", "stem", "path",
     "plant_id", "crop", "group", "cultivar", "date_time",
     "labels": exported boxes (Roboflow) or None, "roboflow": {...} or None}

A Roboflow export is a folder under `paths.roboflow_root` holding COCO files
(`_annotations.coco.json`, usually in `train/`, `valid/`, `test/`) next to their images. Its
images carry no plant id, date or group: the owner sets the group on the label page (decision C8).
The COCO reader follows the COCO format; it has not been run on a real Roboflow export yet.
"""

import json
from pathlib import Path

from phone_analysis import ingest
from phone_analysis.centre_plant import NON_LEAF
from phone_analysis.common import EXIT_BAD_CONFIG, ToolError, repo_path


def stage_of(cls: str) -> str:
    """Class name -> leaf stage (shoot / mature / old). Ported from alocasia-farm `main._stage` (line 647)."""
    c = cls.lower().replace(" ", "").replace("_", "").replace("-", "")
    if "shoot" in c or "newleaf" in c or c.startswith("new"):
        return "shoot"
    if "old" in c or "senes" in c:
        return "old"
    return "mature"


def resolve(config: dict, source: str) -> tuple[str, Path]:
    """`--source` (a folder, or an id under phone_root / roboflow_root) -> (kind, folder)."""
    candidates = [Path(source), repo_path(config["paths"]["phone_root"]) / source,
                  repo_path(config["paths"]["roboflow_root"]) / source]
    for folder in candidates:
        if not folder.is_dir():
            continue
        if (folder / "photos.csv").is_file():
            return "phone", folder
        if any(folder.rglob("_annotations.coco.json")):
            return "roboflow", folder
    raise ToolError(EXIT_BAD_CONFIG, f"no phone session (photos.csv) or Roboflow COCO export found for {source!r}")


def phone_photos(session_dir: Path) -> list[dict]:
    rows = ingest.read_rows(session_dir / "photos.csv")
    ingest.check_rows(rows)
    photos = []
    for row in rows:
        path, reason = ingest.find_photo(session_dir / "raw", row["photo_id"])
        photos.append({"source_kind": "phone", "source_id": session_dir.name, "source_dir": session_dir,
                       "photo_id": row["photo_id"], "stem": path.stem if path else Path(row["photo_id"]).stem,
                       "path": path, "missing": reason,
                       "plant_id": row["plant_id"], "crop": row["crop"], "group": row["group"],
                       "cultivar": row["cultivar"], "date_time": row["date_time"], "labels": None, "roboflow": None,
                       "tray_pos": int(row["tray_pos"]) if row.get("tray_pos") else None, "source_tag": row.get("source") or None,
                       "photo_class": row.get("photo_class") or None, "view": row.get("view") or None,
                       "tray_id": int(row["tray_id"]) if (row.get("tray_id") or "").isdigit() else None,
                       "tray_group": int(row["tray_group"]) if (row.get("tray_group") or "").isdigit() else None})
    return photos


def roboflow_photos(export_dir: Path, non_leaf: set[str], noise: set[str]) -> list[dict]:
    """Every image of every COCO file in the export, with its boxes mapped to this flow's classes."""
    photos = []
    for coco_path in sorted(export_dir.rglob("_annotations.coco.json")):
        coco = json.loads(coco_path.read_text(encoding="utf-8"))
        names = {c["id"]: c["name"] for c in coco.get("categories", [])}
        by_image: dict = {}
        for ann in coco.get("annotations", []):
            by_image.setdefault(ann["image_id"], []).append(ann)
        split = coco_path.parent.name if coco_path.parent != export_dir else None
        for image in coco.get("images", []):
            labels = []
            for ann in by_image.get(image["id"], []):
                name = names.get(ann["category_id"], "")
                low = name.lower()
                if low in noise or (low in non_leaf and low != "canopy"):
                    continue  # weeds, pots, rulers: not objects of this flow
                x, y, w, h = (float(v) for v in ann["bbox"])
                box = {"cls": low if low in ("canopy", "truss") else "leaf", "conf": None,
                       "x1": x, "y1": y, "x2": x + w, "y2": y + h, "area": w * h,
                       "origin": "roboflow_box", "roboflow_class": name, "roboflow_annotation_id": ann.get("id")}
                if box["cls"] == "leaf":
                    box["stage"] = stage_of(name)
                labels.append(box)
            path = coco_path.parent / image["file_name"]
            photos.append({"source_kind": "roboflow", "source_id": export_dir.name, "source_dir": export_dir,
                           "photo_id": image["file_name"], "stem": Path(image["file_name"]).stem,
                           "path": path if path.is_file() else None,
                           "missing": None if path.is_file() else "image file not found next to the COCO file",
                           "plant_id": None, "crop": None, "group": None, "cultivar": None, "date_time": None,
                           "tray_pos": None, "source_tag": None, "photo_class": None, "view": None, "tray_id": None, "tray_group": None,
                           "labels": labels,
                           "roboflow": {"export_id": export_dir.name, "export_version": (coco.get("info") or {}).get("version"),
                                        "split": split, "image_id": image["id"], "file_name": image["file_name"]}})
    return photos


def photos_of(config: dict, source: str) -> tuple[str, Path, list[dict]]:
    kind, folder = resolve(config, source)
    if kind == "phone":
        return kind, folder, phone_photos(folder)
    classes = config["classes"]
    return kind, folder, roboflow_photos(folder, NON_LEAF, {c.lower() for c in classes["roboflow_noise"]})
