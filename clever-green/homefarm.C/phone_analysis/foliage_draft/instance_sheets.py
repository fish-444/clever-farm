"""Contact sheets of the leaf instance proposals, split into photos the box detectors never saw (unseen, 122) and photos
that were among their 175 training images (seen, 145). 20 photos per sheet.

Each photo: canopy boxes (orange), each leaf mask filled in its own colour with its outline, flagged masks outlined red.

Use: python -m phone_analysis.foliage_draft.instance_sheets
"""

import json
import random

from PIL import Image, ImageDraw

from phone_analysis import common
from phone_analysis.foliage_draft import kernels, run

SERIOUS = {"empty_mask", "empty_after_cleanup", "lost_to_overlap", "dropped_parts", "extends_outside_box", "low_sam_score", "split_by_opening"}


def main() -> None:
    cfg = run.load()
    rdir = run.run_dir(cfg)
    src = common.REPO_ROOT / cfg["leaf_instances"]["out_dir"]
    photos = kernels.load_json(rdir / "photos.json")["photos"]
    seen = {m["file_id"] for m in kernels.load_json(rdir / "canopy_v14_match.json")["matches"] if m["file_id"]}
    out = src / "contact_sheets"
    out.mkdir(parents=True, exist_ok=False)
    rng = random.Random(42)
    made = {}
    for group in ("unseen", "seen"):
        chosen = [p for p in photos if (p["file_id"] in seen) == (group == "seen")]
        made[group] = len(chosen)
        for start in range(0, len(chosen), 20):
            chunk = chosen[start:start + 20]
            tiles = []
            for p in chunk:
                doc = kernels.load_json(src / "leaf_instances" / f"{p['file_id']}.json")
                image = Image.open(rdir / "kaggle" / "ds_photos" / "images" / f"{p['file_id']}.jpg").convert("RGB")
                s = 400 / max(image.size)
                image = image.resize((round(image.width * s), round(image.height * s)))
                draw = ImageDraw.Draw(image, "RGBA")
                sc = p["scale"] * s
                for c in doc["canopies"]:
                    draw.rectangle([v * sc for v in c["box"]], outline=(255, 150, 40, 255), width=2)
                flagged = 0
                for leaf in doc["leaves"]:
                    colour = tuple(rng.randrange(60, 255) for _ in range(3))
                    bad = bool(SERIOUS & set(leaf["flags"]))
                    flagged += bad
                    for poly in leaf["polygons"]:
                        pts = [(x * sc, y * sc) for x, y in poly]
                        if len(pts) >= 3:
                            draw.polygon(pts, fill=colour + (105,), outline=(255, 40, 40, 255) if bad else colour + (255,))
                label = f"{p['file_id']} leaves={len(doc['leaves'])} flagged={flagged}"
                draw.rectangle([0, 0, 8 + 6 * len(label), 13], fill=(0, 0, 0, 200))
                draw.text((3, 1), label, fill=(0, 255, 255, 255))
                tiles.append(image)
            sheet = Image.new("RGB", (5 * 400, ((len(tiles) + 4) // 5) * 400), (20, 20, 20))
            for i, t in enumerate(tiles):
                sheet.paste(t, ((i % 5) * 400 + (400 - t.width) // 2, (i // 5) * 400 + (400 - t.height) // 2))
            name = out / f"{group}_{start // 20 + 1:02d}_{chunk[0]['file_id']}-{chunk[-1]['file_id']}.jpg"
            run.assert_not_human(name)
            sheet.save(name, quality=85)
    run.log(cfg, "leaf instance contact sheets (unseen / seen)", json.dumps(made) + f" -> {out.relative_to(common.REPO_ROOT).as_posix()}")
    print(json.dumps(made))


if __name__ == "__main__":
    main()
