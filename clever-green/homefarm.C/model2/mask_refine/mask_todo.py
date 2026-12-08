"""List the leaves the owner should draw masks for, so refine settings can be scored against real masks.

Photos: the first 4 of each check category in runs/261207_inbox_refine/check_list.json (20 photos, already
shown as check images). Leaves: every HUMAN leaf box in those photos (ds_leafbox), numbered in file order.
Writes into <run>/mask_todo/: todo.csv, page/ (the existing label_page.html + data.js, one placeholder
rectangle per human box: the owner redraws each one with R) and an empty human/ for the page's answers.
Numbered guide images go OUTSIDE OneDrive (image-count rule). The placeholders are the human boxes, not SAM
masks, so the drawn masks are not anchored to any refine setting.
"""
import os
import shutil
from datetime import datetime
from urllib.parse import quote
import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate as ev  # noqa: E402
from phone_analysis import overlay  # noqa: E402

TEMPLATE = ev.REPO / "phone_analysis/label_page.html"
OUT = ev.RUN / "mask_todo"

PER_CATEGORY = 4
GUIDES = Path("C:/homefarm_data/homefarm_c_work/inbox_refine/mask_todo_guides")


def pick():
    picks = json.load(open(ev.RUN / "check_list.json", encoding="utf-8"))["picks"]
    got, out = {}, []
    for p in picks:
        if got.get(p["category"], 0) < PER_CATEGORY:
            got[p["category"]] = got.get(p["category"], 0) + 1
            out.append(p)
    return out


def guide(rgb, boxes):
    img = rgb[:, :, ::-1].copy()
    t = max(2, img.shape[1] // 500)
    for i, h in enumerate(boxes, 1):
        x0, y0, x1, y1 = map(int, h["box"])
        cv2.rectangle(img, (x0, y0), (x1, y1), (0, 255, 255), t)
        cv2.putText(img, str(i), (x0 + 4, y0 + 14 * t), cv2.FONT_HERSHEY_SIMPLEX, 0.5 * t, (0, 0, 255), t + 1)
    return img


def item(name, W, H, hum, page_dir):
    objs = []
    for i, h in enumerate(hum, 1):
        x0, y0, x1, y1 = (round(v, 1) for v in h["box"])
        objs.append({"id": f"n{i:02d}", "cls": "leaf", "stage": h.get("stage"), "box": [x0, y0, x1, y1],
                     "polygons": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]]})   # placeholder = the box itself
    img = ev.DS / "ds_leafbox" / f"{name}.jpg"
    return {"schema": "proposal-1", "task": "foliage_leaf_mask", "kind": "model_proposal",
            "note": "placeholders = owner leaf boxes (ds_leafbox); redraw each (R) along the leaf outline",
            "key": name, "source": {"kind": "v14_dataset", "id": "261207_inbox_refine", "photo_id": name, "image": img.as_posix()},
            "photo": {}, "img_size": [W, H], "centre_plant": {"flag": None},
            "provider": {"name": "소유자 잎 상자 (자리표시)", "public_untuned": False}, "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "objects": objs, "image_url": quote(Path(os.path.relpath(img, page_dir)).as_posix())}


def main():
    GUIDES.mkdir(parents=True, exist_ok=True)
    page_dir = OUT / "page"
    page_dir.mkdir(parents=True, exist_ok=True)
    (OUT / "human").mkdir(exist_ok=True)
    rows, items = [], []
    for j, p in enumerate(pick(), 1):
        rgb = ev.load_rgb(p["photo"])
        H, W = rgb.shape[:2]
        hum = ev.human_boxes(p["photo"], W, H)["L"]
        cv2.imencode(".jpg", guide(rgb, hum), [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tofile(
            str(GUIDES / f"todo_{j:02d}_{p['photo']}.jpg"))
        items.append(item(p["photo"], W, H, hum, page_dir))
        for i, h in enumerate(hum, 1):
            rows.append({"order": j, "photo": p["photo"], "category": p["category"], "leaf_no": i, "page_id": f"n{i:02d}",
                         "x0": round(h["box"][0]), "y0": round(h["box"][1]), "x1": round(h["box"][2]), "y1": round(h["box"][3]),
                         "stage": h.get("stage", ""), "drawn": ""})
    shutil.copyfile(TEMPLATE, page_dir / "index.html")
    data = {"task": "foliage_leaf_mask", "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "colours": overlay.COLOURS, "canopy_colours": overlay.CANOPY_COLOURS,
            "human_dir": "model2/runs/261207_inbox_refine/mask_todo/human", "items": items}
    (page_dir / "data.js").write_text("window.LABEL_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n", encoding="utf-8", newline="\n")
    with open(OUT / "todo.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    photos = sorted({r["photo"] for r in rows})
    assert len(photos) == 5 * PER_CATEGORY, len(photos)   # 5 categories, no duplicate photos
    print(len(photos), "photos,", len(rows), "leaves; guides in", GUIDES)


if __name__ == "__main__":
    main()
