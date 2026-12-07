"""Contact sheets of a box detector applied to the 267 photos (owner direction change 2026-11-24).

20 photos per sheet, every photo once. Each box: the model's box with its confidence. Photos that were among the
detector's 175 training images are marked `seen` (their boxes look better than elsewhere).

Use: python -m phone_analysis.foliage_draft.box_sheets canopy|leafbox
"""

import json
import sys

from PIL import Image, ImageDraw

from phone_analysis import common
from phone_analysis.foliage_draft import kernels, run

MODELS = {
    "canopy": {"preds": "models/canopy_detector_v14/v0.1_human_v14/final/predictions_photos.json", "colour": (255, 150, 40), "width": 4},
    "leafbox": {"preds": "models/leaf_box_detector_v14/v0.1_human_v14/final/predictions_photos.json", "colour": (60, 255, 120), "width": 2},
}


def main(which: str) -> None:
    cfg = run.load()
    rdir = run.run_dir(cfg)
    spec = MODELS[which]
    photos = kernels.load_json(rdir / "photos.json")["photos"]
    preds = kernels.load_json(common.REPO_ROOT / spec["preds"])["photos"]
    seen = {m["file_id"] for m in kernels.load_json(rdir / "canopy_v14_match.json")["matches"] if m["file_id"]}
    out = rdir / "contact_sheets_267" / which
    out.mkdir(parents=True, exist_ok=False)
    side, cols = 400, 5
    counts = []
    for start in range(0, len(photos), 20):
        chunk = photos[start:start + 20]
        tiles = []
        for p in chunk:
            image = Image.open(rdir / "kaggle" / "ds_photos" / "images" / f"{p['file_id']}.jpg").convert("RGB")
            s = side / max(image.size)
            image = image.resize((round(image.width * s), round(image.height * s)))
            draw = ImageDraw.Draw(image)
            sc = p["scale"] * s
            items = preds.get(p["file_id"], [])
            counts.append(len(items))
            for it in items:
                box = [v * sc for v in it["box"]]
                draw.rectangle(box, outline=spec["colour"], width=spec["width"])
                if which == "canopy":
                    draw.text((box[0] + 3, box[1] + 2), f"{it['conf']:.2f}", fill=(255, 255, 0))
            label = f"{p['file_id']} n={len(items)}" + (" seen" if p["file_id"] in seen else "")
            draw.rectangle([0, 0, 8 + 7 * len(label), 14], fill=(0, 0, 0))
            draw.text((3, 2), label, fill=(0, 255, 255) if p["file_id"] not in seen else (255, 120, 255))
            tiles.append(image)
        w, h = side, side
        sheet = Image.new("RGB", (cols * w, ((len(tiles) + cols - 1) // cols) * h), (20, 20, 20))
        for i, t in enumerate(tiles):
            sheet.paste(t, ((i % cols) * w + (w - t.width) // 2, (i // cols) * h + (h - t.height) // 2))
        name = out / f"{which}_267_{start // 20 + 1:02d}_{chunk[0]['file_id']}-{chunk[-1]['file_id']}.jpg"
        run.assert_not_human(name)
        sheet.save(name, quality=85)
    zero = sum(1 for c in counts if c == 0)
    run.log(cfg, f"contact sheets of {which} detector on 267 photos", f"{(len(photos) + 19) // 20} sheets in {out.relative_to(common.REPO_ROOT).as_posix()}; "
            f"boxes {sum(counts)}, photos with none {zero}, seen photos {len(seen)}")
    print(json.dumps({"sheets": (len(photos) + 19) // 20, "boxes": sum(counts), "photos_without_box": zero, "median_per_photo": sorted(counts)[len(counts) // 2]}))


if __name__ == "__main__":
    main(sys.argv[1])
