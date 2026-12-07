"""Check measured heights against a step block placed at several bed positions.

The owner places a step block (steps nominally 2, 5, 10, 15 cm; the real step tops measured with
a ruler into `step_block.heights_cm_measured`) inside the scanned area and lists each placement's
footprint. For every placement the heights inside the footprint are split into one cluster per
step (1-D k-means started at the ruler heights, plus a floor cluster at 0 for bed points); the
cluster median is the measured step top. error_cm = measured - ruler height; a step passes when
|error_cm| <= `step_block.max_abs_error_cm`. A step with fewer than `min_points_per_step` points
is `not_found` and fails.

The criterion must be declared before the first run: the first run writes it to a ledger file;
a later run with another `max_abs_error_cm` in the config is refused (exit 4). All numbers are
starting values; the output always says `validated: false`.

Inputs:
- `--depth` .npz: `z_mm` (H, W) bed-frame heights in mm (NaN = no data), `x0_mm`, `y0_mm` (bed x, y
  of pixel [0, 0] centre), `px_mm` (grid spacing; column -> +x, row -> +y).
- `--plane` (optional) JSON with `marker_plane` = {"normal": [a, b, c] (unit, up), "d": d}; height
  above plane = n . p + d (decision D25). Without it the height is `z_mm`.
- `--placements` JSON list of {"name", "box_mm": [x0, y0, x1, y1]} in the bed frame.

Output: JSON `criterion_cm`, `validated`, `plane_used`, `placements` [{name, steps: [{nominal_cm,
true_cm, measured_cm, error_cm, points, status, pass}]}], `missing_placements`, `all_pass`,
`failed_steps` ("name:nominal_cm"), `ledger`, `report` (with `--out`). Exit 0 when every step
passes, 1 when any fails, 4 on config/input errors.

Use: python -m calib.step_block_check --config config/config.json --depth <file.npz>
     --placements <file.json> [--plane <poses.json>] [--ledger <path>] [--out <report.json>]
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_GATE_FAILED,
    EXIT_OK,
    REPO_ROOT,
    ToolError,
    config_hash,
    load,
    make_parser,
    require_values,
    run_cli,
)

TOOL = "step_block_check"
KEYS = ["heights_cm_nominal", "heights_cm_measured", "required_placements", "max_abs_error_cm",
        "min_points_per_step"]
KMEANS_ROUNDS = 20


def _read_json(path: Path, what: str) -> object:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError(EXIT_BAD_CONFIG, f"cannot read {what} {path}: {exc}") from exc


def read_depth(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Bed x, y, z (mm) of every pixel."""
    try:
        with np.load(path, allow_pickle=False) as data:
            z = np.asarray(data["z_mm"], float)
            x0, y0, px = float(data["x0_mm"]), float(data["y0_mm"]), float(data["px_mm"])
    except (OSError, KeyError, ValueError) as exc:
        raise ToolError(EXIT_BAD_CONFIG, f"cannot read depth {path}: {exc}") from exc
    if z.ndim != 2:
        raise ToolError(EXIT_BAD_CONFIG, f"depth {path}: z_mm must be 2-D, got shape {z.shape}")
    rows, cols = np.indices(z.shape)
    return x0 + cols * px, y0 + rows * px, z


def heights(x: np.ndarray, y: np.ndarray, z: np.ndarray, plane_path: Path | None) -> np.ndarray:
    """Height above the marker plane (n . p + d) or, without a plane, z itself."""
    if plane_path is None:
        return z
    plane = _read_json(plane_path, "plane file")
    try:
        normal = np.asarray(plane["marker_plane"]["normal"], float)
        offset = float(plane["marker_plane"]["d"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ToolError(EXIT_BAD_CONFIG, f"plane file {plane_path}: need marker_plane.normal, .d") from exc
    if normal.shape != (3,) or not np.isclose(np.linalg.norm(normal), 1.0, atol=1e-3) or normal[2] <= 0:
        raise ToolError(EXIT_BAD_CONFIG, f"plane file {plane_path}: normal must be a unit vector pointing up")
    return normal[0] * x + normal[1] * y + normal[2] * z + offset


def step_tops(values_mm: np.ndarray, true_mm: list[float]) -> list[tuple[float | None, int]]:
    """Median and point count of each step's cluster (1-D k-means, floor cluster at 0)."""
    centres = np.array([0.0, *true_mm])
    labels = np.zeros(len(values_mm), int)
    for _ in range(KMEANS_ROUNDS):
        labels = np.argmin(np.abs(values_mm[:, None] - centres[None, :]), axis=1)
        new = np.array([values_mm[labels == k].mean() if np.any(labels == k) else centres[k]
                        for k in range(len(centres))])
        if np.allclose(new, centres):
            break
        centres = new
    result = []
    for k in range(1, len(centres)):
        members = values_mm[labels == k]
        result.append((float(np.median(members)) if len(members) else None, len(members)))
    return result


def check_ledger(ledger: Path, criterion: float, config_path: Path) -> None:
    """First run: declare the criterion. Later runs: refuse when the config changed it."""
    if ledger.is_file():
        declared = _read_json(ledger, "criterion ledger")
        if float(declared["max_abs_error_cm"]) != criterion:
            raise ToolError(EXIT_BAD_CONFIG,
                            f"criterion changed after a run: ledger {ledger} declares "
                            f"max_abs_error_cm = {declared['max_abs_error_cm']} "
                            f"(declared_at {declared.get('declared_at')}), config says {criterion}. "
                            "The criterion may only be set before the first run; to declare a new "
                            "one, delete or replace the ledger file consciously",
                            ledger=ledger.as_posix(), declared_cm=declared["max_abs_error_cm"],
                            config_cm=criterion)
        return
    ledger.parent.mkdir(parents=True, exist_ok=True)
    entry = {"max_abs_error_cm": criterion,
             "declared_at": datetime.now(UTC).isoformat(timespec="seconds"),
             "config_hash": config_hash(config_path)}
    ledger.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8", newline="\n")


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    require_values(config, [f"step_block.{key}" for key in KEYS])
    block = config["step_block"]
    nominal = [float(v) for v in block["heights_cm_nominal"]]
    true_cm = [float(v) for v in block["heights_cm_measured"]]
    if len(true_cm) != len(nominal) or len(nominal) == 0:
        raise ToolError(EXIT_BAD_CONFIG, "step_block.heights_cm_measured must have one value per "
                                         "step of step_block.heights_cm_nominal")
    criterion = float(block["max_abs_error_cm"])
    min_points = int(block["min_points_per_step"])

    placements = _read_json(args.placements, "placements file")
    if not isinstance(placements, list) or not placements:
        raise ToolError(EXIT_BAD_CONFIG, f"placements file {args.placements}: need a non-empty list")
    x, y, z = read_depth(args.depth)
    h = heights(x, y, z, args.plane)

    ledger = args.ledger or REPO_ROOT / "calib" / "step_block_criterion.json"
    check_ledger(ledger, criterion, args.config)

    report, failed = [], []
    for placement in placements:
        try:
            name = str(placement["name"])
            bx0, by0, bx1, by1 = (float(v) for v in placement["box_mm"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ToolError(EXIT_BAD_CONFIG, f"bad placement entry: {placement!r}") from exc
        inside = ((x >= min(bx0, bx1)) & (x <= max(bx0, bx1)) & (y >= min(by0, by1))
                  & (y <= max(by0, by1)) & np.isfinite(h))
        steps = []
        for i, (top_mm, points) in enumerate(step_tops(h[inside], [t * 10 for t in true_cm])):
            found = top_mm is not None and points >= min_points
            measured = round(top_mm / 10, 3) if found else None
            error = round(top_mm / 10 - true_cm[i], 3) if found else None
            ok = found and abs(top_mm / 10 - true_cm[i]) <= criterion
            steps.append({"nominal_cm": nominal[i], "true_cm": true_cm[i], "measured_cm": measured,
                          "error_cm": error, "points": points,
                          "status": "ok" if found else "not_found", "pass": bool(ok)})
            if not ok:
                failed.append(f"{name}:{nominal[i]:g}")
        report.append({"name": name, "steps": steps})

    names = {entry["name"] for entry in report}
    result = {"criterion_cm": criterion, "validated": False, "plane_used": args.plane is not None,
              "placements": report,
              "missing_placements": [n for n in block["required_placements"] if n not in names],
              "all_pass": not failed, "failed_steps": failed, "ledger": ledger.as_posix()}
    if args.out:
        result["report"] = args.out.as_posix()
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8", newline="\n")
    return (EXIT_OK if not failed else EXIT_GATE_FAILED), result


def main(argv: list[str] | None = None) -> int:
    parser = make_parser(TOOL, "Check measured step-block heights against ruler heights.")
    parser.add_argument("--depth", type=Path, required=True, help=".npz with z_mm, x0_mm, y0_mm, px_mm")
    parser.add_argument("--placements", type=Path, required=True, help="JSON list of {name, box_mm}")
    parser.add_argument("--plane", type=Path, help="JSON with marker_plane {normal, d}")
    parser.add_argument("--ledger", type=Path, help="criterion ledger (default calib/step_block_criterion.json)")
    parser.add_argument("--out", type=Path, help="also write the report here")
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
