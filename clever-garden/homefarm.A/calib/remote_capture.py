"""Capture one board pose on the Pi, pull the image(s) into the session and check them.

`--cams cam01`, `cam02` or `cam01,cam02`: the cameras are captured one after the other.
Stereo sessions need both cameras in every capture.
Writes on the Pi only under `calibration.pi_calib_dir/<session_id>/`; nothing is deleted there.
Output: JSON `index`, `accepted`, `images[{cam, file, corners, cells_hit, sharpness, verdict,
advice}]`, and the session progress (`accepted_total`, `needed`, `done`, `next_advice`).
A verdict other than `ok` is a result, not an error: exit code 0.
On failure: Pi unreachable -> 2; script or data folder missing on the Pi -> 3; camera path not
set -> 4; the capture itself failed (camera busy, wrong size) -> 1.

Use: python -m calib.remote_capture --config config/config.json --session <id> --cams cam01 [--host <ip>]
"""

from functools import partial
from pathlib import Path

from calib import lock as lock_mod
from calib import remote as remote_mod
from calib import session as session_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_GATE_FAILED,
    EXIT_OK,
    EXIT_REMOTE_MISSING,
    ToolError,
    load,
    make_parser,
    run_cli,
)
from calib.status import progress

TOOL = "remote_capture"


def run(args, connect: remote_mod.Connect = remote_mod.ParamikoRemote) -> tuple[int, dict]:
    config = load(args.config)
    calibration = config["calibration"]
    folder = session_mod.session_dir(config, args.session)
    session = session_mod.read_session(folder)
    cams = [cam.strip() for cam in args.cams.split(",") if cam.strip()]
    known = session_mod.cameras(config)
    if not cams or len(set(cams)) != len(cams) or any(cam not in known for cam in cams):
        raise ToolError(EXIT_BAD_CONFIG, f"--cams must list cameras from {known}")
    if session["mode"] == "stereo" and sorted(cams) != known:
        raise ToolError(EXIT_BAD_CONFIG, f"a stereo session needs --cams {','.join(known)}")
    unset = [cam for cam in cams if not calibration["cameras"][cam]["path"]]
    if unset:
        raise ToolError(EXIT_BAD_CONFIG, f"camera path not set in config for {unset}; "
                                         "run calib.find_cameras first")

    script = calibration["pi_script_path"]
    pi_dir = calibration["pi_calib_dir"].rstrip("/")
    pi_session = f"{pi_dir}/{session['session_id']}"
    index = len(session["captures"]) + 1
    local, still = {}, None
    controls_failed = {}
    remote = remote_mod.open_remote(config, args.host, connect)
    try:
        for needed, command in ((script, "run calib.deploy_capture"),
                                (remote_mod.parent(pi_dir), f"mkdir -p {remote_mod.parent(pi_dir)}")):
            if not remote.exists(needed):
                raise ToolError(EXIT_REMOTE_MISSING, f"not found on the Pi: {needed}", fix=command)
        for path in (pi_dir, pi_session):
            if not remote.exists(path):
                remote_mod.check_writable(config, path)
                remote.mkdir(path)
        # stereo: the first camera once more at the end, to see whether the board moved
        order = [*cams, cams[0]] if session["mode"] == "stereo" else cams
        for number, cam in enumerate(order):
            again = number == len(cams)
            suffix = "_still" if again else ""
            remote_file = f"{pi_session}/{cam}_{index:03d}{suffix}.jpg"
            remote_mod.check_writable(config, remote_file)
            command = remote_mod.capture_command(
                config, calibration["cameras"][cam]["path"], remote_file, script)
            status, out, err = remote.run(command)
            reply = remote_mod.last_json_line(out) or {}
            if status != 0 or "error" in reply:
                detail = reply.get("error") or err.strip()[-300:] or f"exit status {status}"
                session_mod.log(folder, TOOL, f"capture failed on {cam}: {detail}")
                raise ToolError(EXIT_GATE_FAILED, f"capture failed on {cam}: {detail}", cam=cam)
            diffs, _ = lock_mod.compare(config["camera_lock"][cam], {
                "width": reply.get("width"), "height": reply.get("height"),
                **({"fourcc": reply["fourcc"]} if "fourcc" in reply else {}),
                **({"auto_focus": reply["auto_focus"]} if "auto_focus" in reply else {})})
            if diffs:
                lock_mod.add_event("geometry_mismatch", session_mod.now(), args.calib_dir, cam=cam, diffs=diffs)
                raise ToolError(EXIT_BAD_CONFIG, f"{cam} geometry differs from camera_lock: "
                                f"{', '.join(d['key'] for d in diffs)}; image not used", geometry_diffs=diffs)
            controls_failed[cam] = reply.get("controls_failed", [])
            target = folder / "images" / cam / f"{index:03d}{suffix}.jpg"
            target.parent.mkdir(parents=True, exist_ok=True)
            remote.download(remote_file, target)
            if again:
                still = target
            else:
                local[cam] = target
    finally:
        remote.close()

    entry = session_mod.add_capture(config, folder, local, still)
    session = session_mod.read_session(folder)
    state = progress(config, session, cams[0] if session["mode"] == "intrinsics" else known[0])
    session_mod.log(folder, TOOL, f"capture {entry['index']}: accepted={entry['accepted']} {entry['images']}")
    result = {
        "session_id": session["session_id"],
        "index": entry["index"],
        "accepted": entry["accepted"],
        "images": [{"cam": cam, **image, "controls_failed": controls_failed[cam]}
                   for cam, image in entry["images"].items()],
        "accepted_total": state["accepted"],
        "needed": state["needed"],
        "done": state["done"],
        "next_advice": state["next_advice"],
    }
    if "common_corners" in entry:
        result["common_corners"] = entry["common_corners"]
    if "still_check" in entry:
        result["still_check"] = entry["still_check"]
        result["warning"] = entry.get("warning", session_mod.STILL_WARNING)
    return EXIT_OK, result


def main(argv: list[str] | None = None, connect: remote_mod.Connect = remote_mod.ParamikoRemote) -> int:
    parser = make_parser(TOOL, "Capture one board pose through the Pi.", session="required", host=True)
    parser.add_argument("--cams", required=True, help="cam01, cam02 or cam01,cam02")
    parser.add_argument("--calib-dir", type=Path, help="where the event log is; default: calib/")
    return run_cli(TOOL, parser, partial(run, connect=connect), argv)


if __name__ == "__main__":
    raise SystemExit(main())
