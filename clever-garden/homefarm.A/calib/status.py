"""Report where a calibration session stands, or check the config when no session is given.

Without `--session`: JSON `config_ok`, host, camera paths, board size state, `sessions`, and per
calibration stage `ok`, `stale` or `missing` with the reason (`stages`, see calib.stages).
With `--session`: JSON `accepted`, `needed`, `coverage` (rows of 0/1, row 1 = top of the image),
`missing_cells` (`[col, row]`, 0-based), `covered_cells`, `done`, `next_advice`.
Intrinsics sessions report the camera given by `--cam` (default: the first unfinished one) and
all cameras under `cameras`. Stereo sessions count pairs; the coverage map is the first camera's.

Use: python -m calib.status --config config/config.json [--session <id>] [--cam cam01]
"""

from pathlib import Path

from calib import bed_markers
from calib import session as session_mod
from calib.common import EXIT_BAD_CONFIG, EXIT_OK, ToolError, load, make_parser, run_cli
from calib.stages import stage_report
from pi.config_loader import missing_values

TOOL = "status"


def progress(config: dict, session: dict, cam: str) -> dict:
    calibration = config["calibration"]
    gates = calibration["gates"]
    stereo = session["mode"] == "stereo"
    views = session_mod.accepted_views(session, cam)
    needed = gates["stereo"]["min_pairs"] if stereo else gates["intrinsics"]["min_views"]
    cover = session_mod.coverage(views, cam, gates["coverage_grid"])
    missing = session_mod.missing_cells(cover)
    covered = sum(map(sum, cover))
    cells_needed = None if stereo else gates["intrinsics"]["min_coverage_cells"]
    done = len(views) >= needed and (stereo or covered >= cells_needed)
    tilt = f"about {calibration['advice']['tilt_deg']} degrees"
    if done:
        advice = "enough views, run solve"
    elif missing and (stereo or covered < cells_needed):
        advice = f"move the board to the {session_mod.cell_name(missing[0], gates['coverage_grid'])}"
        if len(views) % 2:
            advice += f", tilted {tilt}"
    else:
        advice = f"tilt the board {tilt}, in a different direction than before"
    return {
        "accepted": len(views),
        "needed": needed,
        "coverage": cover,
        "covered_cells": covered,
        "covered_cells_needed": cells_needed,
        "missing_cells": missing,
        "done": done,
        "next_advice": advice,
    }


def config_report(config: dict, calib_dir=None) -> dict:
    calibration = config["calibration"]
    root = session_mod.session_root(config)
    sessions = sorted(p.name for p in root.iterdir() if (p / session_mod.SESSION_FILE).is_file()) \
        if root.is_dir() else []
    return {
        "config_ok": True,
        "pi_host": config["transfer"]["pi_host"],
        "pi_user": config["transfer"]["pi_user"],
        "ssh_key_path_set": bool(config["transfer"]["ssh_key_path"]),
        "camera_paths": {cam: entry["path"] for cam, entry in calibration["cameras"].items()},
        "square_mm_nominal": calibration["board"]["square_mm_nominal"],
        "square_mm_measured": calibration["board"]["square_mm_measured"],
        "gates_validated": calibration["gates"]["_validated"],
        "current_id": calibration["current_id"],
        "rail_current_id": calibration.get("rail_current_id"),
        "motion_not_set": missing_values(config, [f"motion.{k}" for k in config["motion"]
                                                  if not k.startswith("_")]),
        "bed_markers_not_set": missing_values(config, bed_markers.needed_keys(config["bed_markers"])),
        "intrinsics_current_id": calibration.get("intrinsics_current_id"),
        "session_root": root.as_posix(),
        "sessions": sessions,
        **stage_report(config, calib_dir),
    }


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    if not args.session:
        return EXIT_OK, config_report(config, args.calib_dir)
    folder = session_mod.session_dir(config, args.session)
    session = session_mod.read_session(folder)
    cams = session_mod.cameras(config)
    if args.cam and args.cam not in cams:
        raise ToolError(EXIT_BAD_CONFIG, f"unknown camera: {args.cam}")
    result = {
        "session_id": session["session_id"],
        "mode": session["mode"],
        "square_mm_measured": session["board"]["square_mm_measured"],
        "captures": len(session["captures"]),
    }
    if session["mode"] == "rail":
        from pi.hw.motion import rail_visits

        visits = rail_visits(config)
        needed = len(visits) * config["rail_calibration"]["shots_per_position"]
        done = len(session["captures"]) >= needed
        result.update(needed=needed, done=done, positions=len({v["pos_idx"] for v in visits}),
                      next_advice="run solve --mode rail" if done else "run rail_capture")
    elif session["mode"] == "stereo":
        result.update(progress(config, session, cams[0]), coverage_camera=cams[0])
    else:
        per_cam = {cam: progress(config, session, cam) for cam in cams}
        cam = args.cam or next((c for c in cams if not per_cam[c]["done"]), cams[0])
        result.update(per_cam[cam], cam=cam, cameras={
            c: {k: p[k] for k in ("accepted", "needed", "covered_cells", "done")}
            for c, p in per_cam.items()
        })
    return EXIT_OK, result


def main(argv: list[str] | None = None) -> int:
    parser = make_parser(TOOL, "Session progress, or a config check.", session="optional")
    parser.add_argument("--cam", help="intrinsics sessions: which camera to report")
    parser.add_argument("--calib-dir", type=Path, help="default: calib/ in the repository")
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
