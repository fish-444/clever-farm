"""Open Images V7 -> Houseplant / Flowerpot subset, stored only on Kaggle (private kernel output).

No secrets (public buckets). Nothing is dropped by taste: group / depiction flags stay in the box table and
`has_person` is a column, so the owner's open choices (O-OI-2, O-OI-3) can be applied later without a new download.
Local dry run (no images): OI_SPLITS=validation OI_DRY=1 OI_OUT=<temp folder> python run.py
"""
import io
import os
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

APPROVED = True  # standing Kaggle approval from the owner (2026-12-06, USE_DECISION.md)
DRY = os.environ.get("OI_DRY") == "1"
SPLITS = os.environ.get("OI_SPLITS", "validation,test,train").split(",")
OUT = Path(os.environ.get("OI_OUT", "/kaggle/working/open_images_houseplant"))
COMMERCIAL_OK = "unconfirmed"  # images are only "listed as" CC BY 2.0; Google does not verify (read 2026-12-06)
CLASSES = {"/m/03fp41": "Houseplant", "/m/0fm3zh": "Flowerpot"}
PERSON_MIDS = {"/m/01g317", "/m/0dzct"}  # Person, Human face
ALLOWED_LICENCES = {"https://creativecommons.org/licenses/by/2.0/", "https://creativecommons.org/publicdomain/zero/1.0/"}
SHARD = 4000  # images per tar file (keeps the number of output files small)
SIZE_CAP_GB = 17  # /kaggle/working holds about 20 GB

BOX = {"train": "https://storage.googleapis.com/openimages/v6/oidv6-train-annotations-bbox.csv",
       "validation": "https://storage.googleapis.com/openimages/v5/validation-annotations-bbox.csv",
       "test": "https://storage.googleapis.com/openimages/v5/test-annotations-bbox.csv"}
META = {"train": "https://storage.googleapis.com/openimages/2018_04/train/train-images-boxable-with-rotation.csv",
        "validation": "https://storage.googleapis.com/openimages/2018_04/validation/validation-images-with-rotation.csv",
        "test": "https://storage.googleapis.com/openimages/2018_04/test/test-images-with-rotation.csv"}


def licence_ok(url) -> bool:
    return isinstance(url, str) and url.strip() in ALLOWED_LICENCES


assert licence_ok("https://creativecommons.org/licenses/by/2.0/")
assert not licence_ok("https://creativecommons.org/licenses/by-nc/2.0/") and not licence_ok(None) and not licence_ok("")

OUT.mkdir(parents=True, exist_ok=True)

# ---- boxes: the train file is ~2.1 GiB, read in chunks and keep only the wanted rows
parts = []
for split in SPLITS:
    for chunk in pd.read_csv(BOX[split], chunksize=2_000_000):
        part = chunk[chunk.LabelName.isin(set(CLASSES) | PERSON_MIDS)].copy()
        part["split"] = split
        parts.append(part)
rows = pd.concat(parts, ignore_index=True)
with_person = set(rows[rows.LabelName.isin(PERSON_MIDS)].ImageID)
boxes = rows[rows.LabelName.isin(CLASSES)].copy()
boxes["class_name"] = boxes.LabelName.map(CLASSES)
print(boxes.groupby(["split", "class_name"]).agg(boxes=("ImageID", "size"), images=("ImageID", "nunique")))

# ---- per-image licence and author
wanted = set(boxes.ImageID)
meta = pd.concat([pd.read_csv(META[s]).assign(split=s) for s in SPLITS], ignore_index=True)
meta = meta[meta.ImageID.isin(wanted)].copy()
bad = meta[~meta.License.map(licence_ok)]
print("dropped for licence:", len(bad), bad.License.value_counts(dropna=False).to_dict())
meta = meta[meta.License.map(licence_ok)].copy()
boxes = boxes[boxes.ImageID.isin(set(meta.ImageID))]
per_class = boxes.groupby(["ImageID", "class_name"]).size().unstack(fill_value=0)
meta["n_houseplant_boxes"] = meta.ImageID.map(per_class.get("Houseplant", pd.Series(dtype=int))).fillna(0).astype(int)
meta["n_flowerpot_boxes"] = meta.ImageID.map(per_class.get("Flowerpot", pd.Series(dtype=int))).fillna(0).astype(int)
meta["has_person"] = meta.ImageID.isin(with_person)
meta["commercial_ok"] = COMMERCIAL_OK

pd.DataFrame({
    "image_id": meta.ImageID, "source_url": meta.OriginalLandingURL, "licence": meta.License, "author": meta.Author,
    "attribution_text": '"' + meta.Title.fillna("") + '" by ' + meta.Author.fillna("unknown") + ", CC BY 2.0, via Open Images V7",
    "commercial_ok": COMMERCIAL_OK,
}).to_csv(OUT / "attribution_open_images.csv", index=False)
boxes.to_csv(OUT / "boxes_open_images.csv", index=False)  # normalised XMin..YMax and all Is* flags, as published
meta[["ImageID", "split", "OriginalURL", "OriginalLandingURL", "License", "Author", "n_houseplant_boxes",
      "n_flowerpot_boxes", "has_person", "commercial_ok"]].to_csv(OUT / "manifest_open_images.csv", index=False)
estimate_gb = len(meta) * 0.29 / 1000
print("images:", len(meta), "| with person:", int(meta.has_person.sum()), "| estimated GB:", round(estimate_gb, 1))
assert estimate_gb < SIZE_CAP_GB, "estimate over the size cap: stop and ask"

if DRY or not APPROVED:
    raise SystemExit("manifests written, no image fetched")


# ---- images, straight from the public bucket into tar shards
def fetch(row):
    try:
        r = requests.get(f"https://open-images-dataset.s3.amazonaws.com/{row.split}/{row.ImageID}.jpg", timeout=60)
        return row.ImageID, (r.content if r.status_code == 200 else None), r.status_code
    except requests.RequestException as exc:
        return row.ImageID, None, str(exc)


failed, written = [], 0
todo = list(meta[["ImageID", "split"]].itertuples(index=False))
with ThreadPoolExecutor(16) as pool:
    for n in range(0, len(todo), SHARD):
        with tarfile.open(OUT / f"images_{n // SHARD:03d}.tar", "w") as tar:
            for image_id, data, status in pool.map(fetch, todo[n:n + SHARD]):
                if data is None:
                    failed.append(f"{image_id},{status}")
                    continue
                info = tarfile.TarInfo(f"images/{image_id}.jpg")
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
                written += len(data)
        print("shard", n // SHARD, "| GB so far", round(written / 1e9, 2), flush=True)
        assert written / 1e9 < SIZE_CAP_GB, "size cap reached"
(OUT / "failed.csv").write_text("image_id,status\n" + "\n".join(failed))
print("done | images", len(todo) - len(failed), "| failed", len(failed), "| GB", round(written / 1e9, 2))
