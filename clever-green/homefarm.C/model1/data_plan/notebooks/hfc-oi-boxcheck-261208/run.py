"""Box check for Open Images Houseplant boxes (brief BOX_CHECK_BRIEF_OI_HOUSEPLANT.md, 2026-12-08). CPU, no model.

Fixed seed: 160 train boxes with IsGroupOf=0 and 40 with IsGroupOf=1 (group boxes are only ~5 % of train, so they are
oversampled and reported apart). Each cell = the whole photo with the sampled box in red, numbered.
Writes sheet_g0_NN.jpg / sheet_g1_NN.jpg (12 per sheet), sample.csv (number -> ImageID, box, flags).
"""
import tarfile
from pathlib import Path

import pandas as pd
from PIL import Image, ImageDraw

INPUT, OUT = Path("/kaggle/input"), Path("/kaggle/working")
N = {0: 160, 1: 40}
COLS, ROWS, CELL = 3, 4, 480

boxes = pd.read_csv(next(INPUT.rglob("boxes_open_images.csv")))
h = boxes[(boxes.class_name == "Houseplant") & (boxes.split == "train")]
sample = pd.concat([h[h.IsGroupOf == g].sample(n, random_state=0).assign(group=g) for g, n in N.items()])
sample["number"] = sample.groupby("group").cumcount() + 1
sample.to_csv(OUT / "sample.csv", index=False)

need, photos = set(sample.ImageID), {}
for tar_path in sorted(INPUT.rglob("images_*.tar")):
    with tarfile.open(tar_path) as tar:
        for m in tar:
            if Path(m.name).stem in need:
                photos[Path(m.name).stem] = Image.open(tar.extractfile(m)).convert("RGB")
print("photos found", len(photos), "of", len(need), flush=True)

per = COLS * ROWS
for g, part in sample.groupby("group"):
    rows = list(part.itertuples())
    for s in range(0, len(rows), per):
        sheet = Image.new("RGB", (COLS * CELL, ROWS * CELL), "white")
        draw = ImageDraw.Draw(sheet)
        for i, r in enumerate(rows[s:s + per]):
            x, y = (i % COLS) * CELL, (i // COLS) * CELL
            im = photos.get(r.ImageID)
            if im is not None:
                im = im.copy()
                im.thumbnail((CELL - 8, CELL - 8))
                w, hh = im.size
                d = ImageDraw.Draw(im)
                d.rectangle([r.XMin * w, r.YMin * hh, r.XMax * w - 1, r.YMax * hh - 1], outline=(255, 0, 0), width=4)
                sheet.paste(im, (x + 4, y + 4))
            draw.rectangle([x + 4, y + 4, x + 54, y + 34], fill="black")
            draw.text((x + 10, y + 10), str(r.number), fill="white")
        sheet.save(OUT / f"sheet_g{g}_{s // per + 1:02d}.jpg", quality=88)
assert len(photos) == len(need), "some sampled photos are missing from the tars"
print("done", sample.groupby("group").size().to_dict())
