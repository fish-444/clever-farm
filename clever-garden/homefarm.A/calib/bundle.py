"""Small bundle adjustment for the bridge rig: rig poses, marker centres, marker side, board pose.

Used by `calib.survey_markers` (marker positions from many shots, scale from the ChArUco board),
`scan.bundle_adjust` (rig poses of one scan, markers held near their surveyed positions) and the
joint rig pose of one shot (`rig_pose`). No scipy: Levenberg-Marquardt with a numeric Jacobian
and Huber weights (iteratively reweighted). Sizes here are small (tens of poses, a dozen markers).

Model
  rig pose per position p: rotation vector w_p, translation t_p (bed -> cam01, X = R @ X_bed + t)
  camera c at p: from the stereo calibration (X_c = R_s @ X_cam01 + T_s; cam01 = identity)
  marker m: centre (x, y, z); its 4 corners flat and axis-aligned, side s (one shared value)
  board: pose (w_b, t_b) board -> bed; corners from the board layout (known square size)
Residuals: marker / board corner reprojection (px, Huber), and priors (value - prior) / sigma.
Lengths in mm.
"""

from dataclasses import dataclass, field

import cv2
import numpy as np

from calib.bed_markers import CORNER_SIGNS
from calib.rail_model import MM_PER_CM


@dataclass
class Observation:
    pos: object  # position key
    cam: str
    kind: str  # "marker" or "board"
    key: int  # marker id, or -1 for the board
    image_points: np.ndarray  # (N, 2) px
    board_ids: np.ndarray | None = None  # ChArUco corner ids for a board observation


@dataclass
class Problem:
    calib: dict  # cameras.<cam>.K, dist; stereo.R, T_cm
    observations: list[Observation]
    rig_init: dict  # pos -> (rotation 3x3, translation 3)
    markers_init: dict  # id -> xyz
    side_init: float
    marker_prior: dict = field(default_factory=dict)  # id -> (xyz, sigma_mm (3,) or scalar)
    fixed_markers: set = field(default_factory=set)
    free_side: bool = False
    side_prior: tuple | None = None  # (value, sigma)
    board_corners: np.ndarray | None = None  # (N, 3) board layout, board frame
    board_init: tuple | None = None  # (rotation board -> bed, origin)
    huber_px: float | None = 1.0


class Layout:
    """Where each unknown sits in the parameter vector."""

    def __init__(self, problem: Problem) -> None:
        self.positions = sorted(problem.rig_init, key=str)
        self.markers = sorted(m for m in problem.markers_init if m not in problem.fixed_markers)
        self.free_side = problem.free_side
        self.has_board = problem.board_corners is not None
        self.size = 6 * len(self.positions) + 3 * len(self.markers) + int(self.free_side) + 6 * int(self.has_board)

    def pack(self, problem: Problem) -> np.ndarray:
        parts = []
        for pos in self.positions:
            rotation, translation = problem.rig_init[pos]
            parts += [cv2.Rodrigues(np.asarray(rotation, float))[0].ravel(), np.asarray(translation, float)]
        parts += [np.asarray(problem.markers_init[m], float) for m in self.markers]
        if self.free_side:
            parts.append([problem.side_init])
        if self.has_board:
            rotation, origin = problem.board_init
            parts += [cv2.Rodrigues(np.asarray(rotation, float))[0].ravel(), np.asarray(origin, float)]
        return np.concatenate(parts) if parts else np.zeros(0)

    def unpack(self, problem: Problem, x: np.ndarray) -> dict:
        k = 0
        rigs = {}
        for pos in self.positions:
            rigs[pos] = (cv2.Rodrigues(x[k:k + 3])[0], x[k + 3:k + 6])
            k += 6
        markers = {m: np.asarray(v, float) for m, v in problem.markers_init.items()}
        for m in self.markers:
            markers[m] = x[k:k + 3]
            k += 3
        side = problem.side_init
        if self.free_side:
            side = float(x[k])
            k += 1
        board = None
        if self.has_board:
            board = (cv2.Rodrigues(x[k:k + 3])[0], x[k + 3:k + 6])
        return {"rigs": rigs, "markers": markers, "side": side, "board": board}

    def marker_slice(self, marker_id) -> slice:
        k = 6 * len(self.positions) + 3 * self.markers.index(marker_id)
        return slice(k, k + 3)


def camera_pose(calib: dict, cam: str, rotation: np.ndarray, translation: np.ndarray):
    """Camera pose from the rig (cam01) pose."""
    if cam == min(calib["cameras"]):
        return rotation, translation
    stereo_r = np.asarray(calib["stereo"]["R"], float)
    stereo_t = np.asarray(calib["stereo"]["T_cm"], float) * MM_PER_CM
    return stereo_r @ rotation, stereo_r @ translation + stereo_t


def corners(centre: np.ndarray, side: float) -> np.ndarray:
    return np.hstack([centre[:2] + CORNER_SIGNS * side / 2, np.full((4, 1), centre[2])])


def residuals(problem: Problem, layout: Layout, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(reprojection residuals px, prior residuals in sigma units)."""
    state = layout.unpack(problem, x)
    reproj = []
    for obs in problem.observations:
        rotation, translation = camera_pose(problem.calib, obs.cam, *state["rigs"][obs.pos])
        if obs.kind == "marker":
            points = corners(state["markers"][obs.key], state["side"])
        else:
            board_rotation, origin = state["board"]
            points = problem.board_corners[obs.board_ids] @ board_rotation.T + origin
        entry = problem.calib["cameras"][obs.cam]
        projected = cv2.projectPoints(points, cv2.Rodrigues(rotation)[0], translation,
                                      np.asarray(entry["K"], float), np.asarray(entry["dist"], float))[0]
        reproj.append((projected.reshape(-1, 2) - obs.image_points).ravel())
    priors = []
    for m, (value, sigma) in problem.marker_prior.items():
        if m in layout.markers:
            priors.append((state["markers"][m] - np.asarray(value, float)) / np.asarray(sigma, float))
    if layout.free_side and problem.side_prior is not None:
        priors.append([(state["side"] - problem.side_prior[0]) / problem.side_prior[1]])
    return (np.concatenate(reproj) if reproj else np.zeros(0),
            np.concatenate([np.ravel(p) for p in priors]) if priors else np.zeros(0))


def solve(problem: Problem, max_iterations: int = 50) -> dict:
    """Levenberg-Marquardt with Huber weights on the reprojection residuals."""
    layout = Layout(problem)
    x = layout.pack(problem)

    def stacked(values: np.ndarray, weights: np.ndarray | None) -> np.ndarray:
        reproj, priors = residuals(problem, layout, values)
        if weights is not None:
            reproj = reproj * weights
        return np.concatenate([reproj, priors])

    def huber_weights(values: np.ndarray) -> np.ndarray:
        reproj, _ = residuals(problem, layout, values)
        if problem.huber_px is None:
            return np.ones_like(reproj)
        # per corner (x and y together)
        norms = np.repeat(np.hypot(reproj[0::2], reproj[1::2]), 2)
        return np.sqrt(np.where(norms <= problem.huber_px, 1.0, problem.huber_px / np.maximum(norms, 1e-12)))

    damping = 1e-3
    weights = huber_weights(x)
    current = stacked(x, weights)
    cost = float(current @ current)
    for _ in range(max_iterations):
        jacobian = np.empty((len(current), layout.size))
        for k in range(layout.size):
            step = 1e-6 * max(1.0, abs(x[k]))
            probe = x.copy()
            probe[k] += step
            jacobian[:, k] = (stacked(probe, weights) - current) / step
        normal = jacobian.T @ jacobian
        gradient = jacobian.T @ current
        improved = False
        for _ in range(10):
            try:
                delta = -np.linalg.solve(normal + damping * np.diag(np.diag(normal) + 1e-9), gradient)
            except np.linalg.LinAlgError:
                damping *= 10
                continue
            trial = x + delta
            trial_res = stacked(trial, weights)
            trial_cost = float(trial_res @ trial_res)
            if trial_cost < cost:
                x, current, cost = trial, trial_res, trial_cost
                damping = max(damping / 10, 1e-12)
                improved = True
                break
            damping *= 10
        weights = huber_weights(x)
        current = stacked(x, weights)
        cost = float(current @ current)
        if not improved or np.linalg.norm(delta) < 1e-9 * (1 + np.linalg.norm(x)):
            break
    reproj, priors = residuals(problem, layout, x)
    per_corner = np.hypot(reproj[0::2], reproj[1::2])
    dof = max(1, len(current) - layout.size)
    variance = cost / dof
    try:
        covariance = np.linalg.inv(jacobian.T @ jacobian) * variance
    except np.linalg.LinAlgError:
        covariance = None
    state = layout.unpack(problem, x)
    return {**state, "layout": layout, "x": x, "covariance": covariance,
            "reproj_corner_px": per_corner, "reproj_rms_px": float(np.sqrt(np.mean(per_corner ** 2))) if len(per_corner) else None,
            "prior_rms": float(np.sqrt(np.mean(priors ** 2))) if len(priors) else None}


def marker_sigma(result: dict, marker_id) -> list[float] | None:
    """1-sigma (x, y, z) of a free marker centre from the covariance."""
    layout, covariance = result["layout"], result["covariance"]
    if covariance is None or marker_id not in layout.markers:
        return None
    block = covariance[layout.marker_slice(marker_id), layout.marker_slice(marker_id)]
    return np.sqrt(np.clip(np.diag(block), 0, None)).tolist()


def per_observation_rms(problem: Problem, result: dict) -> list[float]:
    """Reprojection RMS (px) of each observation, in order."""
    errors, k = [], 0
    for obs in problem.observations:
        n = len(obs.image_points)
        chunk = result["reproj_corner_px"][k:k + n]
        errors.append(float(np.sqrt(np.mean(chunk ** 2))))
        k += n
    return errors


def rig_pose(calib: dict, detections: dict, markers: dict, init: tuple | None = None,
             huber_px: float | None = 1.0) -> dict | None:
    """Joint rig (cam01) pose of one shot from the markers both cameras see, markers fixed.

    `detections`: {cam: {marker id: (4, 2) corners}}. `init`: (rotation, translation) start; when
    None, the single-camera PnP of the camera that sees the most markers is used.
    Returns None when no camera sees `min_visible_for_pose` markers.
    """
    from calib.pose_from_markers import solve_marker_pnp

    seen = {cam: found for cam, found in detections.items() if len(found) >= markers["min_visible_for_pose"]}
    if not seen:
        return None
    if init is None:
        cam = max(seen, key=lambda c: len(seen[c]))
        pose = solve_marker_pnp(seen[cam], cam, calib, markers)
        if pose is None:
            return None
        rotation, translation = pose.rotation, pose.translation
        if cam != min(calib["cameras"]):  # back to the rig
            stereo_r = np.asarray(calib["stereo"]["R"], float)
            stereo_t = np.asarray(calib["stereo"]["T_cm"], float) * MM_PER_CM
            rotation, translation = stereo_r.T @ rotation, stereo_r.T @ (translation - stereo_t)
        init = (rotation, translation)
    observations = [Observation("p", cam, "marker", m, np.asarray(c, float))
                    for cam, found in detections.items() for m, c in found.items()]
    problem = Problem(calib, observations, {"p": init},
                      {int(m): np.asarray(v, float) for m, v in markers["positions_mm"].items()},
                      float(markers["marker_mm"]), fixed_markers={int(m) for m in markers["positions_mm"]},
                      huber_px=huber_px)
    result = solve(problem)
    rotation, translation = result["rigs"]["p"]
    return {"rotation": rotation, "translation": translation, "centre": -rotation.T @ translation,
            "markers": {cam: len(found) for cam, found in detections.items()},
            "reproj_px": result["reproj_rms_px"]}
