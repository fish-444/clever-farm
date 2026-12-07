"""Bed markers: two strips of ArUco markers along the long (x) bed edges (D27, config `bed_markers`).

A marker's position is its centre in the bed frame (mm). Where it comes from, best first:
  survey   `calib/marker_survey_<bed_markers.survey_id>.json` (calib.survey_markers), x, y, z
           per marker with an uncertainty;
  ruler    `positions_x_mm[id]` per marker, with the strip's `y_mm` and `z_mm + z_offset_mm`;
  nominal  `strips.<s>.x_start_mm + k * spacing_mm_nominal` (the printed ruler), same y and z.
Every marker is assumed flat, edges parallel to the bed axes, printed "+y" edge toward bed +y
(`docs/frames.md`). Units: mm on the bed, pixels in the image.
"""

import json
from pathlib import Path

import cv2
import numpy as np

from calib.common import EXIT_BAD_CONFIG, REPO_ROOT, ToolError, require_values

STRIPS = ("front", "back")
# Marker corners in ArUco order (top-left, top-right, bottom-right, bottom-left), seen from
# above with +x to the right and +y up; unit: half a marker side.
CORNER_SIGNS = np.array([[-1, 1], [1, 1], [1, -1], [-1, -1]], float)


def all_ids(block: dict) -> list[int]:
    return [i for strip in STRIPS for i in block["strips"][strip]["ids"]]


def strip_of(block: dict, marker_id: int) -> str:
    return next(s for s in STRIPS if marker_id in block["strips"][s]["ids"])


def survey_path(survey_id: str, calib_dir: Path | None = None) -> Path:
    return (calib_dir or REPO_ROOT / "calib") / f"marker_survey_{survey_id}.json"


def ruler_positions(block: dict) -> tuple[dict[str, list[float]], str]:
    """Marker centres from the ruler values (or the printed nominal spacing). Needs the strip y."""
    positions, sources = {}, set()
    for strip in STRIPS:
        entry = block["strips"][strip]
        z_mm = entry["z_mm"] + (block["z_offset_mm"] or 0)
        for k, marker_id in enumerate(entry["ids"]):
            ruler = (block["positions_x_mm"] or {}).get(str(marker_id))
            if ruler is not None:
                x_mm, source = float(ruler), "ruler"
            else:
                x_mm, source = entry["x_start_mm"] + k * block["spacing_mm_nominal"], "nominal"
            sources.add(source)
            positions[str(marker_id)] = [float(x_mm), float(entry["y_mm"]), float(z_mm)]
    return positions, "+".join(sorted(sources))


def needed_keys(block: dict) -> list[str]:
    keys = ["bed_markers.marker_mm_measured"]
    for strip in STRIPS:
        keys.append(f"bed_markers.strips.{strip}.y_mm")
        rulers = block["positions_x_mm"] or {}
        if any(str(i) not in rulers for i in block["strips"][strip]["ids"]):
            keys.append(f"bed_markers.strips.{strip}.x_start_mm")
    return keys


def settings(config: dict, measured: bool = True, calib_dir: Path | None = None) -> dict:
    """The marker block for the pose code: `dictionary`, `ids`, `positions_mm` {id: [x, y, z]},
    `marker_mm`, `sigma_mm` {id: mm} (survey only), `source`, `min_visible_for_pose`.

    With `measured`, refused while the values the positions need are null (names the keys).
    """
    block = config["bed_markers"]
    if block["dictionary"] == config["calibration"]["board"]["dictionary"]:
        raise ToolError(EXIT_BAD_CONFIG, "bed_markers.dictionary must differ from "
                                         "calibration.board.dictionary")
    aruco_dictionary(block["dictionary"])
    ids = all_ids(block)
    if len(set(ids)) != len(ids):
        raise ToolError(EXIT_BAD_CONFIG, "bed_markers.strips: a marker id is used twice")
    markers = {"dictionary": block["dictionary"], "ids": ids,
               "strips": {s: list(block["strips"][s]["ids"]) for s in STRIPS},
               "min_visible_for_pose": block["min_visible_for_pose"],
               "marker_mm": block["marker_mm_measured"] or block["marker_mm_nominal"],
               "positions_mm": None, "sigma_mm": None, "source": None}
    if not measured:
        return markers
    if block["survey_id"]:
        path = survey_path(block["survey_id"], calib_dir)
        if not path.is_file():
            raise ToolError(EXIT_BAD_CONFIG, f"marker survey not found: {path}")
        survey = json.loads(path.read_text(encoding="utf-8"))
        absent = [i for i in ids if str(i) not in survey["markers"]]
        if absent:
            raise ToolError(EXIT_BAD_CONFIG, f"marker survey {block['survey_id']} has no ids {absent}; "
                                             "survey again (calib.survey_markers)")
        markers.update(
            positions_mm={str(i): survey["markers"][str(i)]["xyz_mm"] for i in ids},
            sigma_mm={str(i): survey["markers"][str(i)]["sigma_mm"] for i in ids},
            marker_mm=survey["marker_mm"], source=f"survey {block['survey_id']}")
        return markers
    require_values(config, needed_keys(block))
    positions, source = ruler_positions(block)
    markers.update(positions_mm=positions, marker_mm=block["marker_mm_measured"], source=source)
    return markers


def aruco_dictionary(name: str) -> cv2.aruco.Dictionary:
    dictionary_id = getattr(cv2.aruco, name, None)
    if dictionary_id is None:
        raise ToolError(EXIT_BAD_CONFIG, f"unknown ArUco dictionary: {name}")
    return cv2.aruco.getPredefinedDictionary(dictionary_id)


def detect(image: np.ndarray, markers: dict) -> dict[int, np.ndarray]:
    """{marker id: its 4 corners, (4, 2) pixels} for the configured ids found in the image."""
    gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    parameters = cv2.aruco.DetectorParameters()
    parameters.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    detector = cv2.aruco.ArucoDetector(aruco_dictionary(markers["dictionary"]), parameters)
    corners, ids, _ = detector.detectMarkers(gray)
    if ids is None:
        return {}
    wanted = set(markers["ids"])
    return {int(i): c.reshape(4, 2).astype(np.float64)
            for i, c in zip(ids.ravel(), corners) if int(i) in wanted}


def corners_at(centre: np.ndarray, side_mm: float) -> np.ndarray:
    """The 4 corners (4, 3) of a flat, axis-aligned marker with this centre and side."""
    centre = np.asarray(centre, float)
    return np.hstack([centre[:2] + CORNER_SIGNS * side_mm / 2, np.full((4, 1), centre[2])])


def object_corners(markers: dict, marker_id: int) -> np.ndarray:
    """The 4 corners of one marker in the bed frame, (4, 3) mm, same order as `detect`."""
    return corners_at(markers["positions_mm"][str(marker_id)], float(markers["marker_mm"]))
