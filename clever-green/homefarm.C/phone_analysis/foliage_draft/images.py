"""The 267 `foliage_whole` photos of the owner-confirmed sort manifest -> work images for this run.

Per photo: decode (HEIC / JPG), EXIF orientation, embedded profile -> sRGB (phone_analysis.preprocess.to_srgb,
the Step 3 measurement branch), shrink to `photos.work_long_side_px`, JPEG `photos.jpeg_quality`.
Written to runs/<run_id>/kaggle/ds_photos/images/<file_id>.jpg (the Kaggle dataset folder) and the list to
runs/<run_id>/photos.json. The source photos are only read.

Use: python -m phone_analysis.foliage_draft.images
"""

import csv
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image

from phone_analysis import common, preprocess  # common registers the HEIC opener
from phone_analysis.foliage_draft import run


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def select(cfg: dict) -> list[dict]:
    manifest = common.REPO_ROOT / "data" / "sorted" / "manifest.csv"
    with manifest.open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    never = {s.lower() for s in cfg["photos"]["never_use_stems"]}
    chosen = [r for r in rows if r["class"] == cfg["photos"]["manifest_class"]]
    bad = [r["path"] for r in chosen if Path(r["path"]).stem.lower() in never]
    if bad:
        raise SystemExit(f"never-use photos are in the selection: {bad}")
    if len(chosen) != cfg["photos"]["expected_count"]:
        raise SystemExit(f"{len(chosen)} {cfg['photos']['manifest_class']} photos, expected {cfg['photos']['expected_count']}")
    return [{"file_id": r["file_id"], "stem": Path(r["path"]).stem, "key": Path(r["path"]).stem.lower(), "src": r["path"],
             "label_source_class": r["label_source"], "exif_datetime": r["exif_datetime"] or None} for r in chosen]


def convert(job: tuple[dict, str, int, int]) -> dict:
    photo, out_dir, long_side, quality = job
    out = Path(out_dir) / f"{photo['file_id']}.jpg"
    with Image.open(photo["src"]) as image:
        image.load()
        srgb, info = preprocess.to_srgb(image)
    width, height = srgb.size
    scale = min(1.0, long_side / max(width, height))
    small = srgb if scale == 1.0 else srgb.resize((round(width * scale), round(height * scale)), Image.LANCZOS)
    if out.exists():
        raise run.WouldOverwrite(f"would overwrite {out}")
    small.save(out, quality=quality)
    return {**photo, "src_sha256": sha256(Path(photo["src"])), "orig_size": [width, height], "work_size": list(small.size),
            "scale": small.size[0] / width, "work_file": f"images/{out.name}", "source_profile": info["source_profile"],
            "profile_converted": info["profile_converted"], "flags": info["flags"]}


def main() -> None:
    cfg = run.load()
    photos = select(cfg)
    out_dir = run.run_dir(cfg) / "kaggle" / "ds_photos" / "images"
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = [(p, str(out_dir), cfg["photos"]["work_long_side_px"], cfg["photos"]["jpeg_quality"]) for p in photos]
    with ProcessPoolExecutor(max_workers=6) as pool:
        done = list(pool.map(convert, jobs, chunksize=4))
    run.write_new(run.run_dir(cfg) / "photos.json", {"run_id": cfg["run_id"], "label_source": run.LABEL_SOURCE,
                                                    "coordinates": "original photo pixels, EXIF orientation applied",
                                                    "photos": done})
    run.log(cfg, "images: 267 foliage_whole photos -> sRGB work JPGs", f"{len(done)} written")
    print(json.dumps({"tool": "foliage_draft.images", "photos": len(done), "out": out_dir.as_posix()}))


if __name__ == "__main__":
    main()
