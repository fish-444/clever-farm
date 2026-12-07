"""Rail model: the map from motor x to the rig pose in the bed frame (one rail axis, D18).

Parts, all kept in a rail result (`docs/frames.md`):
  line + scale       centre = origin + axis * scale * x   (axis: unit vector in the bed frame)
  residual table     what the line leaves over at each grid x (sag, sideways drift), linear
                     between grid positions, clamped outside
  rotation table     bridge rotation at each grid x relative to the mean rig rotation
                     (roll, pitch, yaw about bed x, y, z), linear between grid positions
Lengths in mm. Rig = cam01; the other camera follows from the stereo calibration.
Rotation convention: the rig rotation (bed -> cam01) at x is `R(x) = R_mean @ D(x).T`, where
`D(x)` turns the bridge in the bed frame; D is stored as a rotation vector in degrees.
"""

import cv2
import numpy as np

MM_PER_CM = 10


def mean_rotation(rotations: list[np.ndarray]) -> np.ndarray:
    """Rotation closest to the average of the given rotation matrices."""
    u, _, vt = np.linalg.svd(np.sum(rotations, axis=0))
    return u @ np.diag([1.0, 1.0, np.linalg.det(u @ vt)]) @ vt


def angle_deg(first: np.ndarray, second: np.ndarray) -> float:
    """Angle between two rotations."""
    cosine = (np.trace(first.T @ second) - 1) / 2
    return float(np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0))))


def bridge_turn_deg(reference: np.ndarray, rotation: np.ndarray) -> np.ndarray:
    """(roll, pitch, yaw) degrees of the bridge turn D with rotation = reference @ D.T."""
    turn = (reference.T @ rotation).T  # D
    return np.degrees(cv2.Rodrigues(turn)[0].ravel())


def _stereo(calib: dict) -> tuple[np.ndarray, np.ndarray]:
    return (np.asarray(calib["stereo"]["R"], float),
            np.asarray(calib["stereo"]["T_cm"], float) * MM_PER_CM)


def rig_from_camera(cam_id: str, rotation: np.ndarray, translation: np.ndarray,
                    calib: dict) -> tuple[np.ndarray, np.ndarray]:
    """Rig (first camera) pose from one camera's pose; both as X_cam = R @ X_bed + t."""
    if cam_id == min(calib["cameras"]):
        return rotation, translation
    stereo_r, stereo_t = _stereo(calib)  # X2 = R @ X1 + T
    return stereo_r.T @ rotation, stereo_r.T @ (translation - stereo_t)


def camera_from_rig(cam_id: str, rotation: np.ndarray, translation: np.ndarray,
                    calib: dict) -> tuple[np.ndarray, np.ndarray]:
    if cam_id == min(calib["cameras"]):
        return rotation, translation
    stereo_r, stereo_t = _stereo(calib)
    return stereo_r @ rotation, stereo_r @ translation + stereo_t


def fit_line(commanded: np.ndarray, measured: np.ndarray) -> dict:
    """Least-squares line + scale model. `commanded` (N,), `measured` (N, 3) rig centres."""
    commanded = np.asarray(commanded, float).ravel()
    measured = np.asarray(measured, float)
    if len(np.unique(commanded)) < 2:
        raise ValueError("the rail fit needs at least 2 different positions")
    design = np.column_stack([np.ones(len(commanded)), commanded])
    origin, slope = np.linalg.lstsq(design, measured, rcond=None)[0]
    scale = float(np.linalg.norm(slope))
    return {"origin_mm": origin.tolist(), "axis": (slope / scale).tolist(), "scale": scale}


def line_predict(model: dict, commanded: np.ndarray) -> np.ndarray:
    """Rig centres (N, 3) of the line + scale part for commanded positions (N,)."""
    commanded = np.asarray(commanded, float).reshape(-1, 1)
    return np.asarray(model["origin_mm"], float) + commanded * model["scale"] * np.asarray(model["axis"], float)


def table_1d(xs: list[float], values: np.ndarray) -> dict:
    return {"x_mm": [float(x) for x in xs], "values": np.asarray(values, float).tolist()}


def interpolate(table: dict, x_mm: float) -> np.ndarray:
    """Linear between table positions, clamped outside."""
    xs = np.asarray(table["x_mm"], float)
    values = np.asarray(table["values"], float)
    if len(xs) == 1:
        return values[0]
    return np.array([np.interp(x_mm, xs, values[:, k]) for k in range(values.shape[1])])


def predict(rail: dict, x_mm: float) -> tuple[np.ndarray, np.ndarray]:
    """Rig pose at a commanded position from a rail result: (centre mm, bed -> rig rotation)."""
    model = rail["model"]
    centre = line_predict(model, [x_mm])[0] + interpolate(rail["residual_table"], x_mm)
    turn = cv2.Rodrigues(np.radians(interpolate(rail["rotation_table"], x_mm)))[0]
    return centre, np.asarray(model["rig_rotation"], float) @ turn.T


def to_motor(rail: dict, bed_x: float) -> float:
    """Commanded x that puts the rig centre over bed x; line + scale part only."""
    model = rail["model"]
    step = model["scale"] * model["axis"][0]
    return (float(bed_x) - model["origin_mm"][0]) / step
