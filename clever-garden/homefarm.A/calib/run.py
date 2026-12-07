"""One command per calibration step (prompt 05 A): new session -> auto-capture -> solve -> verify.

Use: python -m calib.run <step> [--cam camXX] [--manual | --rail-sweep] [--placement NAME] ...
Steps: lock, photometric, intrinsics, stereo, rail, markers make|survey, step-block,
       color flat-field|reference|ambient, status.
It is a thin layer over the existing tools (check_lock, new_session, remote_capture's path,
solve, verify, rail_capture, make_marker_strips, survey_markers, status) and prints ONE JSON line
with the result and a Korean `todo_ko` built from what solve already reports (coverage cells,
tilt and distance spread, gates). One automatic extra capture + re-solve is allowed, then it stops.
Activation stays `calib.activate --confirm` unless `calibration.auto_activate` is true (default
false, D39). State: the existing session files only (an unfinished session of the same step is
continued).
Where it runs: `lock`, `intrinsics --manual`, `stereo` (without sweep views), `markers`,
`status` on the PC (the Pi is reached over SSH); `photometric`, `intrinsics --rail-sweep`, `rail`,
`color` on the Pi (they drive the relay, the servos, the rail and the cameras through `pi/hw`).
"""

from __future__ import annotations

import argparse
import json
from functools import partial
from pathlib import Path

from calib import auto_capture as auto
from calib import session as session_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_GATE_FAILED,
    EXIT_OK,
    REPO_ROOT,
    ToolError,
    load,
    make_parser,
    require_values,
    run_cli,
)

TOOL = "run"
STEPS = ("lock", "photometric", "intrinsics", "stereo", "rail", "markers", "step-block", "color", "status")
VERTICAL = {"top": "위", "middle": "가운데", "bottom": "아래"}
HORIZONTAL = {"left": "왼쪽", "centre": "가운데", "right": "오른쪽"}


def ns(**kwargs) -> argparse.Namespace:
    return argparse.Namespace(**kwargs)


def cell_ko(cell: list[int], grid: list[int]) -> str:
    """`cell` (col, row) in Korean words as the camera sees it, e.g. "오른쪽 아래"."""
    from calib.session import _third

    vertical = _third(cell[1], grid[1], ("top", "middle", "bottom"))
    horizontal = _third(cell[0], grid[0], ("left", "centre", "right"))
    if (vertical, horizontal) == ("middle", "centre"):
        return "가운데"
    if vertical == "middle":
        return f"{HORIZONTAL[horizontal]} 가장자리"
    if horizontal == "centre":
        return f"{VERTICAL[vertical]} 가장자리"
    return f"{HORIZONTAL[horizontal]} {VERTICAL[vertical]}"


def todo_from_solve(config: dict, summary: dict, mode: str, sweep: bool = False) -> list[str]:
    """Korean guidance from the numbers `calib.solve` already reports."""
    todo = []
    limits = config["calibration"]["gates"]["intrinsics"]
    grid = limits["coverage_report_grid"]
    for cam, entry in (summary.get("cameras") or {}).items():
        seen = set()
        for cell in entry.get("empty_cells") or []:
            words = cell_ko(cell, grid)
            if words not in seen:
                seen.add(words)
                todo.append(f"{cam}: 화면 {words} 칸 비었음 → 보드를 그쪽에 다시 놓기")
        tilt = entry.get("tilt_deg") or {}
        low = limits["tilt_target_deg"][0]
        if mode == "intrinsics" and tilt and (tilt.get("views_in_target", 0) < 3 or tilt.get("max", 0) < low):
            todo.append(f"{cam}: 기울인 사진 부족 → " + ("40° 받침으로 한 번 더" if sweep else
                                                   f"보드를 {low}–{limits['tilt_target_deg'][1]}° 기울여 몇 장 더"))
        distance = entry.get("distance_mm") or {}
        if mode == "intrinsics" and not sweep and distance and \
                distance.get("max", 0) - distance.get("min", 0) < limits["distance_band_mm"]:
            todo.append(f"{cam}: 거리 다양성 부족 → 카메라 높이(보드까지 거리)를 바꿔 몇 장 더")
    for name, gate in (summary.get("gates") or {}).items():
        if not gate["pass"]:
            todo.append(f"기준 미달 {name}: {gate['value']} (기준 {gate['limit']})")
    return todo


# -- sessions -------------------------------------------------------------------------------


def open_session(config: dict, mode: str, mount_state: str, cam: str | None = None) -> Path | None:
    """The newest session of this mode and mount state that is not finished for `cam`."""
    root = session_mod.session_root(config)
    if not root.is_dir():
        return None
    for folder in sorted(root.iterdir(), reverse=True):
        if not (folder / session_mod.SESSION_FILE).is_file():
            continue
        session = session_mod.read_session(folder)
        if session["mode"] != mode or session.get("mount_state") != mount_state:
            continue
        result_path = folder / session_mod.RESULT_FILE
        if not result_path.is_file():
            return folder
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if mode == "intrinsics" and cam and cam not in result.get("cameras", {}):
            return folder
        return None
    return None


def new_session(args, config: dict, mode: str, mount_state: str) -> Path:
    from calib import new_session as new_mod

    square = config["calibration"]["board"]["square_mm_measured"]
    if mode in ("intrinsics", "stereo", "rail"):
        require_values(config, ["calibration.board.square_mm_measured"])
    _, out = new_mod.run(ns(config=args.config, mode=mode, square_mm=square, mount_state=mount_state))
    return Path(out["folder"])


def session_for(args, config: dict, mode: str, mount_state: str, cam: str | None = None) -> Path:
    return open_session(config, mode, mount_state, cam) or new_session(args, config, mode, mount_state)


def solve(args, folder: Path, mode: str, cam: str | None = None) -> tuple[int, dict]:
    from calib import solve as solve_mod

    try:
        return solve_mod.run(ns(config=args.config, session=folder.name, mode=mode, cam=cam,
                                calib_dir=args.calib_dir, log_dir=getattr(args, "log_dir", None)))
    except ToolError as exc:
        return exc.code, {"error": str(exc), **exc.fields}


def activation(config: dict, args, folder: Path, ready: bool) -> dict:
    if not ready:
        return {"activated": False}
    command = f"python -m calib.activate --config {args.config} --session {folder.name} --confirm"
    if not config["calibration"]["auto_activate"]:
        return {"activated": False, "activate_cmd": command}
    from calib import activate as activate_mod

    _, out = activate_mod.run(ns(config=args.config, session=folder.name, confirm=True, calib_dir=args.calib_dir))
    return {"activated": True, **out}


# -- hardware (Pi) --------------------------------------------------------------------------


def pi_hardware(config: dict) -> dict:
    """Cameras, rail, interlock and lamp on the Pi, through the pi/hw factories only."""
    from pi.hw.interlock import Interlock
    from pi.hw.led_tilt import make_tilt_driver
    from pi.hw.motion import make_driver, make_lamp
    from pi.hw.real import UsbCamera

    cameras = {cam: UsbCamera(cam, config) for cam in session_mod.cameras(config)}
    driver = make_driver(config)
    tilt = make_tilt_driver(config)
    interlock = Interlock(driver, tilt, config, REPO_ROOT / config["led_tilt"]["log_file"])
    return {"cameras": cameras, "driver": driver, "interlock": interlock, "lamp": make_lamp(config)}


def homed(hardware: dict) -> dict:
    hardware["driver"].home()
    return hardware


# -- steps ----------------------------------------------------------------------------------


def step_lock(args, config, connect) -> tuple[int, dict]:
    from calib import check_lock

    out, worst = {}, EXIT_OK
    for cam in session_mod.cameras(config):
        try:
            code, result = check_lock.run(ns(config=args.config, cam=cam, host=args.host, calib_dir=args.calib_dir),
                                          connect=connect)
        except ToolError as exc:
            code, result = exc.code, {"error": str(exc), **exc.fields}
        out[cam] = result
        worst = max(worst, code)
    todo = [f"{cam}: {r['error']}" for cam, r in out.items() if "error" in r]
    return worst, {"cameras": out, "todo_ko": "; ".join(todo) or "설정 잠금 확인 완료"}


def step_intrinsics_manual(args, config, connect) -> tuple[int, dict]:
    from calib import remote as remote_mod

    cam = args.cam or session_mod.cameras(config)[0]
    require_values(config, [f"calibration.cameras.{cam}.path", "calibration.board.square_mm_measured"])
    folder = session_for(args, config, "intrinsics", "unmounted", cam)
    attempts = []
    code, summary = EXIT_GATE_FAILED, {}
    for round_number in range(2):  # one automatic extra capture + re-solve, then stop
        remote = remote_mod.open_remote(config, args.host, connect)
        try:
            source = remote_source(config, remote, folder)
            preview = None if args.no_preview else auto.cv2_preview(config, folder, cam)
            attempts.append(auto.capture_loop(config, folder, source, [cam], max_frames=args.max_frames,
                                              preview=preview))
        finally:
            remote.close()
        code, summary = solve(args, folder, "intrinsics", cam)
        if code == EXIT_OK:
            break
    todo = todo_from_solve(config, summary, "intrinsics")
    result = json.loads((folder / session_mod.RESULT_FILE).read_text(encoding="utf-8")) \
        if (folder / session_mod.RESULT_FILE).is_file() else {}
    both = all(c in result.get("cameras", {}) for c in session_mod.cameras(config))
    other = [c for c in session_mod.cameras(config) if c not in result.get("cameras", {})]
    if code == EXIT_OK and other:
        todo.append(f"다음 카메라: python -m calib.run intrinsics --cam {other[0]} --manual")
    return code, {"session_id": folder.name, "cam": cam, "capture": attempts, "solve": summary,
                  "solve_rounds": len(attempts), **activation(config, args, folder, code == EXIT_OK and both),
                  "todo_ko": "; ".join(todo) or "통과"}


def remote_source(config, remote, folder):  # a seam for the tests
    return auto.RemoteSource(config, remote, folder.name, folder)


def step_intrinsics_sweep(args, config, hardware) -> tuple[int, dict]:
    from pi.hw.motion import rail_grid

    require_values(config, ["calibration.board.square_mm_measured", "motion.x_travel_mm", "motion.park_x_mm"])
    placement = args.placement or config["calibration"]["rail_sweep"]["placements"][0]
    hw = homed(hardware(config))
    folder = session_for(args, config, "intrinsics", "mounted")
    sweep = auto.rail_sweep(config, folder, auto.LocalSource(hw["cameras"]), hw["interlock"], placement,
                            rail_grid(config))
    cams = session_mod.cameras(config)
    grid = config["calibration"]["gates"]["coverage_grid"]
    todo = []
    for cam, col, row, kind in sweep["unreachable_cells"]:
        where = cell_ko([col, row], grid)
        todo.append(f"{cam}: 화면 {where} 칸 비었음 → 보드를 앞/뒤(베드 y)로 옮겨 다시" if kind == "long_axis"
                    else f"{cam}: 화면 {where} 칸은 레일 끝 밖 → 보드를 레일 방향으로 옮겨 다시")
    if sweep["degenerate_focal"]:
        todo.append("평평한 배치만 있음(초점거리 퇴화) → 40° 받침으로 기울인 배치 한 번 더 "
                    "(--placement tilt_+x 등)")
    solved, worst = {}, EXIT_OK
    for cam in cams:
        code, summary = solve(args, folder, "intrinsics", cam)
        solved[cam] = summary
        worst = max(worst, code)
        todo += [t for t in todo_from_solve(config, summary, "intrinsics", sweep=True) if t not in todo]
    verified = verify_against_active(args, config, folder)
    remaining = [p for p in config["calibration"]["rail_sweep"]["placements"] if p not in sweep["placements_used"]]
    if worst != EXIT_OK and remaining:
        todo.append(f"다음 배치: python -m calib.run intrinsics --rail-sweep --placement {remaining[0]}")
    return worst, {"session_id": folder.name, "sweep": sweep, "solve": solved, "verify": verified,
                   **activation(config, args, folder, worst == EXIT_OK),
                   "todo_ko": "; ".join(dict.fromkeys(todo)) or "통과"}


def verify_against_active(args, config, folder: Path) -> dict | None:
    """After a mounted session: the existing calib.verify checks the active unmounted intrinsics."""
    from calib import verify as verify_mod

    active = config["calibration"].get("intrinsics_current_id")
    if not active:
        return None
    try:
        _, out = verify_mod.run(ns(config=args.config, session=folder.name, calib_dir=args.calib_dir))
    except ToolError as exc:
        return {"error": str(exc)}
    return out


def step_stereo(args, config, connect) -> tuple[int, dict]:
    """Pairs from the newest mounted sweep session where both cameras kept the same stop; else live."""
    folder = new_session(args, config, "stereo", "mounted")
    source = open_sweep_with_pairs(config)
    reused = 0
    if source is not None:
        session = session_mod.read_session(source)
        cams = session_mod.cameras(config)
        for capture in session["captures"]:
            if all(c in capture["images"] and capture["images"][c]["verdict"] == "ok" for c in cams):
                index = len(session_mod.read_session(folder)["captures"]) + 1
                files = {}
                for cam in cams:
                    target = folder / "images" / cam / f"{index:03d}.jpg"
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes((source / capture["images"][cam]["file"]).read_bytes())
                    files[cam] = target
                session_mod.add_capture(config, folder, files)
                reused += 1
    if not auto.done(config, folder, session_mod.cameras(config)):
        from calib import remote as remote_mod

        remote = remote_mod.open_remote(config, args.host, connect)
        try:
            auto.capture_loop(config, folder, remote_source(config, remote, folder),
                              session_mod.cameras(config), pair=True, max_frames=args.max_frames)
        finally:
            remote.close()
    code, summary = solve(args, folder, "stereo")
    todo = todo_from_solve(config, summary, "stereo")
    baseline = (summary.get("stereo") or {}).get("baseline_vs_ruler_mm")
    return code, {"session_id": folder.name, "pairs_from_sweep": reused, "solve": summary,
                  "baseline_vs_ruler_mm": baseline, **activation(config, args, folder, code == EXIT_OK),
                  "todo_ko": "; ".join(todo) or "통과"}


def open_sweep_with_pairs(config: dict) -> Path | None:
    root = session_mod.session_root(config)
    if not root.is_dir():
        return None
    for folder in sorted(root.iterdir(), reverse=True):
        if (folder / session_mod.SESSION_FILE).is_file():
            session = session_mod.read_session(folder)
            if session["mode"] == "intrinsics" and session.get("mount_state") == "mounted" and \
                    any(c.get("placement") for c in session["captures"]):
                return folder
    return None


def step_rail(args, config, hardware) -> tuple[int, dict]:
    from calib import rail_capture

    hw = hardware(config)
    folder = new_session(args, config, "rail", "mounted")
    code, captured = rail_capture.run(ns(config=args.config, session=folder.name, home_only=False,
                                         calib_dir=args.calib_dir), driver=hw["driver"], cameras=hw["cameras"])
    code, summary = solve(args, folder, "rail")
    todo = [] if code == EXIT_OK else [summary.get("error", "rail solve failed")]
    return code, {"session_id": folder.name, "capture": captured, "solve": summary,
                  **activation(config, args, folder, code == EXIT_OK),
                  "todo_ko": "; ".join(todo) or "레일 결과 보고됨 (기준 없음); 속도 후보는 logs/rail_speed_candidates.csv"}


def step_markers(args, config) -> tuple[int, dict]:
    if args.action == "make":
        from calib import make_marker_strips

        code, out = make_marker_strips.run(ns(config=args.config, out_dir=None))
        return code, {**out, "todo_ko": "100 %로 인쇄 → 스트립 부착 → 마커 크기와 위치를 자로 재기; "
                                        "color_ref_position_snippet을 config.json color_ref.position에 붙여 넣기"}
    if args.action == "survey":
        from calib import survey_markers

        if not args.scan:
            raise ToolError(EXIT_BAD_CONFIG, "markers survey needs --scan <id> (a dedicated scan with the board on the bed)")
        code, out = survey_markers.run(ns(config=args.config, scan=args.scan, root=None,
                                          square_mm=config["calibration"]["board"]["square_mm_measured"],
                                          confirm=False, calib_dir=args.calib_dir))
        return code, {**out, "todo_ko": "결과 확인 후: python -m calib.survey_markers ... --confirm"}
    raise ToolError(EXIT_BAD_CONFIG, "markers needs make or survey")


def step_color(args, config, hardware) -> tuple[int, dict]:
    from calib import color as color_mod
    from pi.hw.motion import rail_grid

    hw = hardware(config)
    cams = session_mod.cameras(config)
    values = color_mod.fixed_photometric(config, cams)
    color_mod.led_only(config, hw.get("interlock"), hw["lamp"])
    refused = color_mod.apply_photometric(hw["cameras"], values)
    if args.action == "ambient":
        out = {cam: color_mod.ambient_ratio(config, hw["cameras"][cam], hw["lamp"]) for cam in cams}
        todo = sorted({r["todo_ko"] for r in out.values() if r["todo_ko"]})
        return EXIT_OK if not todo else EXIT_GATE_FAILED, {"cameras": out, "todo_ko": "; ".join(todo) or "통과"}
    if args.action == "flat-field":
        homed(hw)
        folder = new_session(args, config, "flatfield", "mounted")
        captured = color_mod.capture_flatfield(config, folder, hw["cameras"], hw["interlock"], rail_grid(config))
        solved = color_mod.solve_flatfield(config, folder)
    elif args.action == "reference":
        folder = new_session(args, config, "color", "mounted")
        session = session_mod.read_session(folder)
        entry = {"index": 1, "images": {}, "accepted": True}
        for cam in cams:
            path = folder / "images" / cam / "001.jpg"
            path.parent.mkdir(parents=True, exist_ok=True)
            color_mod.board_mod.write_image(path, hw["cameras"][cam].capture())
            entry["images"][cam] = {"file": path.relative_to(folder).as_posix()}
        session["captures"].append(entry)
        session_mod.write_session(folder, session)
        captured = {"frames": len(cams)}
        solved = color_mod.solve_reference(config, folder, args.calib_dir)
    else:
        raise ToolError(EXIT_BAD_CONFIG, "color needs flat-field, reference or ambient")
    session = session_mod.read_session(folder)
    result = color_mod.write_result(folder, color_mod.result_body(config, session, session["mode"], solved))
    todo = ["색 기준 patch_values가 없어 보정은 계산하지 않음 → color_ref.patch_values 채우기"] \
        if args.action == "reference" and not config["color_ref"]["patch_values"] else []
    return EXIT_OK, {"session_id": folder.name, "calib_id": result["calib_id"], "capture": captured,
                     "controls_refused": refused, "result": {k: v for k, v in solved.items() if k != "patch_values"},
                     **activation(config, args, folder, True), "todo_ko": "; ".join(todo) or "통과"}


def step_photometric(args, config, hardware) -> tuple[int, dict]:
    from calib import photometric as photo_mod

    hw = hardware(config)
    out = photo_mod.run(config, hw["cameras"], hw.get("interlock"), hw["lamp"])
    ok = all(r["ok"] for r in out["cameras"].values())
    return (EXIT_OK if ok else EXIT_GATE_FAILED), out


def run(args, connect=None, hardware=pi_hardware) -> tuple[int, dict]:
    from calib import remote as remote_mod

    connect = connect or remote_mod.ParamikoRemote
    config = load(args.config)
    step = args.step
    if step == "lock":
        code, out = step_lock(args, config, connect)
    elif step == "photometric":
        code, out = step_photometric(args, config, hardware)
    elif step == "intrinsics":
        code, out = (step_intrinsics_sweep(args, config, hardware) if args.rail_sweep
                     else step_intrinsics_manual(args, config, connect))
    elif step == "stereo":
        code, out = step_stereo(args, config, connect)
    elif step == "rail":
        code, out = step_rail(args, config, hardware)
    elif step == "markers":
        code, out = step_markers(args, config)
    elif step == "color":
        code, out = step_color(args, config, hardware)
    elif step == "step-block":
        raise ToolError(EXIT_BAD_CONFIG, "step-block needs a height map from prompt 07; then run "
                                         "python -m calib.step_block_check --depth <npz> --placements <json>",
                        todo_ko="프롬프트 07 이후에 단차 블록 확인")
    else:
        from calib import status

        code, out = status.run(ns(config=args.config, session=None, cam=None, calib_dir=args.calib_dir))
        out["todo_ko"] = "python -m calib.next --config config/config.json 로 다음 할 일 확인"
    return code, {"step": step, **({"action": args.action} if args.action else {}), **out}


def main(argv: list[str] | None = None, connect=None, hardware=pi_hardware) -> int:
    parser = make_parser(TOOL, "One calibration step: session, auto-capture, solve, verify.", host=True)
    parser.add_argument("step", choices=STEPS)
    parser.add_argument("action", nargs="?", help="markers: make|survey; color: flat-field|reference|ambient")
    parser.add_argument("--cam")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--manual", action="store_true", help="intrinsics: board by hand, cameras loose (default)")
    mode.add_argument("--rail-sweep", action="store_true", help="intrinsics: board on wedge stands, rail sweeps")
    parser.add_argument("--placement", help="rail sweep: one of calibration.rail_sweep.placements")
    parser.add_argument("--scan", help="markers survey: the scan id")
    parser.add_argument("--max-frames", type=int, help="override calibration.auto_capture.max_frames")
    parser.add_argument("--no-preview", action="store_true", help="no preview window (agents)")
    parser.add_argument("--calib-dir", type=Path, help="default: calib/ in the repository")
    parser.add_argument("--log-dir", type=Path, help="rail: where rail_speed_candidates.csv goes")
    return run_cli(TOOL, parser, partial(run, connect=connect, hardware=hardware), argv)


if __name__ == "__main__":
    raise SystemExit(main())
