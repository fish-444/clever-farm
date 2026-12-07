"""Input prep (Step 3 rev 2, section 1): one lossless sRGB PNG per photo, the image every number is read from.

Per photo, written to `data/work/<session_id>/srgb/<photo stem>.png`:
1. decode HEIC / JPG / PNG (never re-encoded to JPG);
2. apply the EXIF orientation;
3. convert the embedded colour profile to sRGB (iPhones save Display P3). A photo without a profile
   is taken as sRGB and flagged `profile_assumed_srgb`. A profile whose description says sRGB is kept
   as it is. The conversion is relative colorimetric: colours outside sRGB are clipped to its gamut;
4. keep the resolution; 8 bits per channel (the source bit depth is recorded);
5. return the EXIF values and the profile name for `photo_quality.csv`.

The PNG is a working file: it can always be rebuilt from `raw/` and is not truth. `raw/` is only read.
No brightness, contrast or colour change of any other kind is made here (measurement branch).
"""

import io
from pathlib import Path

from PIL import Image, ImageCms, ImageOps

from phone_analysis import common, ingest

SRGB = ImageCms.createProfile("sRGB")
FLAG_ASSUMED = "profile_assumed_srgb"
FLAG_UNREADABLE = "profile_unreadable_assumed_srgb"
DEPTH_OF_MODE = {"1": 1, "L": 8, "P": 8, "RGB": 8, "RGBA": 8, "CMYK": 8, "YCbCr": 8, "LAB": 8, "I;16": 16, "I;16B": 16, "I;16L": 16,
                 "I": 32, "F": 32}


def to_srgb(image: Image.Image) -> tuple[Image.Image, dict]:
    """An opened image -> (oriented 8-bit sRGB image, {"source_profile", "profile_converted", "source_bit_depth", "flags"})."""
    icc = image.info.get("icc_profile")
    depth = image.info.get("bit_depth") or DEPTH_OF_MODE.get(image.mode)
    out = ImageOps.exif_transpose(image)
    if out.mode != "RGB":
        out = out.convert("RGB")
    info = {"source_profile": None, "profile_converted": False, "source_bit_depth": depth, "flags": []}
    if not icc:
        info["flags"].append(FLAG_ASSUMED)
        return out, info
    try:
        profile = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        name = (ImageCms.getProfileDescription(profile) or "").strip()
    except Exception:  # a broken profile: nothing to convert with; said, not hidden
        info["flags"].append(FLAG_UNREADABLE)
        return out, info
    info["source_profile"] = name
    if "srgb" not in name.lower():
        out = ImageCms.profileToProfile(out, profile, SRGB, renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC, outputMode="RGB")
        info["profile_converted"] = True
    return out, info


def work_png(config: dict, session_id: str, stem: str) -> Path:
    return common.repo_path(config["paths"]["work_root"]) / session_id / "srgb" / f"{stem}.png"


def prepare(config: dict, session_id: str, photo_path: Path, force: bool = False) -> dict:
    """Write (or reuse) the sRGB PNG of one photo. -> {"png", "width", "height", "source_format", "exif", ...to_srgb info}."""
    target = work_png(config, session_id, photo_path.stem)
    with Image.open(photo_path) as image:
        image.load()
        source_format = image.format
        srgb, info = to_srgb(image)
    if force or not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        srgb.save(target, format="PNG", compress_level=int(config["preprocess"]["png_compress_level"]))
    meta = ingest.read_meta(photo_path)
    return {"png": target, "width": srgb.width, "height": srgb.height, "source_format": source_format,
            "raw_sha256": meta["sha256"], "exif": meta["exif"], **info}


def read_rgb(png: Path):
    """The working PNG as an H x W x 3 uint8 array."""
    import numpy as np

    with Image.open(png) as image:
        return np.asarray(image.convert("RGB"))
