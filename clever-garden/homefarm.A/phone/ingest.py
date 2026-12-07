"""Camera-free mode (D23): pot positions from up to 3 phone photos with the bed markers in view.

Purpose: when no rig cameras are used, the user takes 1 to `phone_mode.max_photos` photos from
above (left, centre, right). Each photo must show at least `phone_mode.min_markers_per_photo`
bed markers; the markers give the photo's pose in the bed frame.
Intrinsics: the EXIF 35 mm-equivalent focal length when the photo has it; otherwise the focal
length is estimated from the flat bed markers (homography; needs photos that are not taken
straight down; all photos are combined). Principal point at the image centre, no distortion.
Which one was used is recorded.
Pots: `pot_detector` (placeholder) per photo, projected to the plane z =
`capture_loop.pot_plane_z_mm`, grouped across photos within `phone_mode.consistent_mm`. A pot
seen in two or more photos also gets a coarse height (closest point of the photos' rays).
Everything is an `estimate`.
Output: `<phone_mode.root>/<session_id>/pots.json`; JSON summary.
On failure: 0 or too many photos, unreadable photo -> exit code 4; a photo with too few markers
or no usable focal length -> exit code 1, naming the photo.

Use: python -m phone.ingest --config config/config.json --photos a.jpg b.jpg c.jpg
"""

import argparse
import json
import struct
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from calib import bed_markers as markers_mod
from calib import board as board_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_GATE_FAILED,
    EXIT_OK,
    ToolError,
    load,
    make_parser,
    run_cli,
)
from scan import pots as pots_mod

TOOL = "ingest"
FULL_FRAME_DIAGONAL_MM = 43.27  # 36 x 24 mm film, the reference of the 35 mm-equivalent focal length
EXIF_FOCAL_35MM = 0xA405
EXIF_IFD_POINTER = 0x8769


def exif_focal_35mm(data: bytes) -> float | None:
    """`FocalLengthIn35mmFilm` from a JPEG's EXIF block, or None."""
    if not data.startswith(b"\xff\xd8"):
        return None
    k = 2
    while k + 4 <= len(data) and data[k] == 0xFF:
        marker, length = data[k + 1], struct.unpack(">H", data[k + 2:k + 4])[0]
        if marker == 0xE1 and data[k + 4:k + 10] == b"Exif\x00\x00":
            return _tiff_focal(data[k + 10:k + 2 + length])
        if marker == 0xDA:
            break
        k += 2 + length
    return None


def _tiff_focal(tiff: bytes) -> float | None:
    if tiff[:2] not in (b"II", b"MM"):
        return None
    order = "<" if tiff[:2] == b"II" else ">"

    def entries(offset: int):
        count = struct.unpack(order + "H", tiff[offset:offset + 2])[0]
        for n in range(count):
            at = offset + 2 + 12 * n
            tag, kind, _ = struct.unpack(order + "HHI", tiff[at:at + 8])
            yield tag, kind, tiff[at + 8:at + 12]

    try:
        ifd0 = struct.unpack(order + "I", tiff[4:8])[0]
        for tag, _, value in entries(ifd0):
            if tag == EXIF_IFD_POINTER:
                for sub_tag, kind, sub_value in entries(struct.unpack(order + "I", value)[0]):
                    if sub_tag == EXIF_FOCAL_35MM and kind == 3:
                        focal = struct.unpack(order + "H", sub_value[:2])[0]
                        return float(focal) if focal > 0 else None
    except struct.error:
        return None
    return None


def focal_from_homographies(homographies: list[np.ndarray]) -> float | None:
    """Focal length (px) from plane homographies (bed xy -> pixels, principal point at 0):
    the two orthogonality constraints of each, solved for 1/f^2 by least squares."""
    rows, rights = [], []
    for h in homographies:
        h = h / np.linalg.norm(h[:, :2])
        a1, a2 = h[0, 0] * h[0, 1] + h[1, 0] * h[1, 1], h[2, 0] * h[2, 1]
        b1, b2 = h[0, 0] ** 2 + h[1, 0] ** 2 - h[0, 1] ** 2 - h[1, 1] ** 2, h[2, 0] ** 2 - h[2, 1] ** 2
        rows += [a1, b1]
        rights += [-a2, -b2]
    rows, rights = np.asarray(rows), np.asarray(rights)
    if np.linalg.norm(rows) < 1e-12:
        return None
    w = float(rights @ rows / (rows @ rows))
    # w = 1 / f^2 must be positive and well determined (straight-down photos give no information)
    if w <= 0 or np.linalg.norm(rights) < 1e-9 * np.linalg.norm(rows):
        return None
    return float(1 / np.sqrt(w))


def ingest(config: dict, paths: list[Path], session_id: str, root: Path, calib_dir: Path | None = None) -> tuple[int, dict]:
    phone = config["phone_mode"]
    if not 1 <= len(paths) <= phone["max_photos"]:
        raise ToolError(EXIT_BAD_CONFIG, f"give 1 to {phone['max_photos']} photos, got {len(paths)}",
                        photos=len(paths))
    markers = markers_mod.settings(config, calib_dir=calib_dir)
    photos, failed = [], []
    for path in paths:
        image = board_mod.read_image(path)
        found = markers_mod.detect(image, markers)
        entry = {"file": Path(path).as_posix(), "image": image, "found": found, "markers": len(found),
                 "focal_35mm": exif_focal_35mm(Path(path).read_bytes())}
        if len(found) < phone["min_markers_per_photo"]:
            failed.append({"file": entry["file"], "markers": len(found),
                           "advice": "retake from above with the bed marker strips in view"})
        photos.append(entry)
    if failed:
        raise ToolError(EXIT_GATE_FAILED, f"{len(failed)} photo(s) show fewer than "
                                          f"{phone['min_markers_per_photo']} bed markers", failed=failed)

    def object_image(entry: dict) -> tuple[np.ndarray, np.ndarray]:
        ids = sorted(entry["found"])
        return (np.concatenate([markers_mod.object_corners(markers, i) for i in ids]),
                np.concatenate([entry["found"][i] for i in ids]))

    homographies = []
    for entry in photos:
        height, width = entry["image"].shape[:2]
        entry["size"] = (width, height)
        objects, pixels = object_image(entry)
        centred = pixels - np.array([width / 2, height / 2])
        homographies.append(cv2.findHomography(objects[:, :2], centred)[0])
    estimated = focal_from_homographies(homographies)
    for entry in photos:
        width, height = entry["size"]
        if entry["focal_35mm"]:
            focal, source = entry["focal_35mm"] / FULL_FRAME_DIAGONAL_MM * np.hypot(width, height), "exif_35mm"
        elif estimated is not None:
            focal, source = estimated, "marker_homography"
        else:
            raise ToolError(EXIT_GATE_FAILED, "no focal length: the photos have no EXIF focal length and "
                                              "were taken too straight down to estimate it; take at least "
                                              "one photo at a slant", failed=[{"file": entry["file"]}])
        entry["K"] = np.array([[focal, 0, width / 2], [0, focal, height / 2], [0, 0, 1]])
        entry["focal_source"] = source
        objects, pixels = object_image(entry)
        ok, rvec, tvec = cv2.solvePnP(objects, pixels, entry["K"], np.zeros(5), flags=cv2.SOLVEPNP_IPPE)
        if not ok:
            raise ToolError(EXIT_GATE_FAILED, f"no pose for {entry['file']}", failed=[{"file": entry["file"]}])
        entry["R"], entry["t"] = cv2.Rodrigues(rvec)[0], tvec.ravel()
        projected = cv2.projectPoints(objects, rvec, tvec, entry["K"], np.zeros(5))[0].reshape(-1, 2)
        entry["reproj_px"] = float(np.sqrt(np.mean(np.sum((projected - pixels) ** 2, axis=1))))

    plane_z = config["capture_loop"]["pot_plane_z_mm"]
    detector = pots_mod.DarkDiscDetector(config["pot_detector"], markers)
    sightings = []
    for number, entry in enumerate(photos):
        points = detector.detect(entry["image"])
        xy = pots_mod.to_plane(points, entry["K"], np.zeros(5), entry["R"], entry["t"], plane_z)
        for point_px, point_xy in zip(points, xy):
            sightings.append({"view": number, "xy": point_xy,
                              "ray": pots_mod.ray(point_px, entry["K"], np.zeros(5), entry["R"], entry["t"])})
    pots = []
    for pot in pots_mod.cluster(sightings, phone["consistent_mm"]):
        point = pots_mod.triangulate(pot) if pot["views"] >= 2 else None
        pots.append({"pot_id": pot["pot_id"], "xy_mm": [round(v, 1) for v in pot["xy_mm"]],
                     "photos": pot["views"], "spread_mm": round(pot["spread_mm"], 1),
                     "height_mm": None if point is None else round(float(point[2]), 1),
                     "estimate": True})
    folder = root / session_id
    folder.mkdir(parents=True, exist_ok=True)
    result = {
        "session_id": session_id,
        "frame": "bed", "units": "mm", "plane_z_mm": plane_z,
        "photos": [{"file": e["file"], "markers": e["markers"], "focal_px": round(float(e["K"][0, 0]), 1),
                    "focal_source": e["focal_source"], "reproj_px": round(e["reproj_px"], 3),
                    "camera_centre_mm": [round(v, 1) for v in (-e["R"].T @ e["t"]).tolist()]} for e in photos],
        "marker_source": markers["source"],
        "pots": pots,
        "note": "estimates; heights only where two or more photos see the same pot",
        "validated": phone["_validated"],
    }
    (folder / "pots.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    return EXIT_OK, {**result, "pots_file": (folder / "pots.json").as_posix()}


def run(args: argparse.Namespace) -> tuple[int, dict]:
    config = load(args.config)
    session_id = args.session or f"{datetime.now():%Y%m%d_%H%M%S}_phone"
    root = args.root or Path(config["phone_mode"]["root"])
    return ingest(config, list(args.photos), session_id, root, args.calib_dir)


def main(argv: list[str] | None = None) -> int:
    parser = make_parser(TOOL, "Pot positions from 1 to 3 phone photos (camera-free mode).",
                         session="optional")
    parser.prog = "python -m phone.ingest"
    parser.add_argument("--photos", type=Path, nargs="*", default=[])
    parser.add_argument("--root", type=Path, help="default: phone_mode.root in config")
    parser.add_argument("--calib-dir", type=Path, help="where a marker survey is; default calib/")
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
