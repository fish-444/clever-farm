"""List the USB cameras on the Pi and measure how bright each one sees, to tell them apart.

Both cameras have the same USB id, so they are told apart by port only (`/dev/v4l/by-path/...`).
Run it, ask the owner to cover one lens, run it again: the path whose brightness dropped is
the covered camera.
Read-only on the Pi: lists `calibration.capture.device_glob`, then runs the capture script from
stdin without `--out`, so no file is written there.
Output: JSON `candidates[{path, brightness, formats, mjpg_1280x800}]`, `pi_opencv_version` or
`missing_opencv`, `configured` (paths now in config). Brightness is null when OpenCV is missing
on the Pi. `formats`: what `v4l2-ctl --list-formats-ext` lists ([{fourcc, sizes: ["WxH"]}]);
`mjpg_1280x800`: whether 1280 x 800 MJPG is offered (null when v4l2-ctl is missing; apt
v4l-utils). Report only: `camera_lock` is never changed here (D43: the owner switches it).
On failure: Pi unreachable -> exit code 2; no camera found -> exit code 3.

Write the paths to config only after the owner approved them:
  python -m calib.find_cameras --config config/config.json --set cam01=<path> --set cam02=<path> --confirm
(no connection is made in this form; it sets `calibration.cameras.<cam>.path`).

Use: python -m calib.find_cameras --config config/config.json [--host <ip>] [--session <id>]
"""

import re
import shlex
from functools import partial

from calib import remote as remote_mod
from calib import session as session_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_OK,
    EXIT_REMOTE_MISSING,
    REPO_ROOT,
    ToolError,
    load,
    make_parser,
    run_cli,
    save_config,
)

TOOL = "find_cameras"
CAPTURE_SCRIPT = REPO_ROOT / "pi" / "calib_capture.py"
INSTALL_V4L2 = "sudo apt install -y v4l-utils"
FORMAT_LINE = re.compile(r"^\s*\[\d+\]:\s*'(?P<fourcc>[A-Z0-9 ]{4})'")
SIZE_LINE = re.compile(r"^\s*Size:\s*\w+\s+(?P<w>\d+)x(?P<h>\d+)")


def parse_formats(text: str) -> list[dict]:
    """[{fourcc, sizes: ["WxH", ...]}] from `v4l2-ctl --list-formats-ext` output."""
    formats: list[dict] = []
    for line in text.splitlines():
        found = FORMAT_LINE.match(line)
        if found:
            formats.append({"fourcc": found["fourcc"].strip(), "sizes": []})
            continue
        size = SIZE_LINE.match(line)
        if size and formats:
            label = f"{size['w']}x{size['h']}"
            if label not in formats[-1]["sizes"]:
                formats[-1]["sizes"].append(label)
    return formats


def offers(formats: list[dict] | None, fourcc: str, width: int, height: int) -> bool | None:
    if formats is None:
        return None
    return any(f["fourcc"] == fourcc and f"{width}x{height}" in f["sizes"] for f in formats)


def list_formats(remote, path: str) -> list[dict] | None:
    """Formats of one camera, or None when `v4l2-ctl` is not on the Pi."""
    status, out, _ = remote.run(f"v4l2-ctl --list-formats-ext -d {shlex.quote(path)}")
    return parse_formats(out) if status == 0 else None


def _log_folder(config: dict, session_id: str | None):
    return session_mod.session_dir(config, session_id) if session_id else session_mod.session_root(config)


def set_paths(args, config: dict) -> tuple[int, dict]:
    cameras = config["calibration"]["cameras"]
    chosen = {}
    for item in args.set:
        cam, _, path = item.partition("=")
        if cam not in cameras or not path.startswith("/dev/"):
            raise ToolError(EXIT_BAD_CONFIG, f"--set needs <camera>=/dev/..., got: {item}")
        chosen[cam] = path
    if len(set(chosen.values())) != len(chosen):
        raise ToolError(EXIT_BAD_CONFIG, "two cameras cannot share one path")
    if not args.confirm:
        raise ToolError(EXIT_BAD_CONFIG, "--confirm is required: the owner approves the paths first",
                        would_set=chosen)
    for cam, path in chosen.items():
        cameras[cam]["path"] = path
    save_config(args.config, config)
    session_mod.log(_log_folder(config, args.session), TOOL, f"camera paths set: {chosen}")
    return EXIT_OK, {
        "configured": {cam: entry["path"] for cam, entry in cameras.items()},
        "note": "capture.cameras.<cam>.path (daily capture) was not changed",
    }


def run(args, connect: remote_mod.Connect = remote_mod.ParamikoRemote) -> tuple[int, dict]:
    config = load(args.config)
    if args.set:
        return set_paths(args, config)
    calibration = config["calibration"]
    log_folder = _log_folder(config, args.session)
    remote = remote_mod.open_remote(config, args.host, connect)
    try:
        status, out, _ = remote.run(f"ls -1 {calibration['capture']['device_glob']}")
        paths = sorted(line.strip() for line in out.splitlines() if line.strip()) if status == 0 else []
        if not paths:
            raise ToolError(EXIT_REMOTE_MISSING,
                            f"no camera found at {calibration['capture']['device_glob']} on the Pi")
        version = remote_mod.opencv_version(remote)
        script = CAPTURE_SCRIPT.read_bytes()
        candidates = []
        for path in paths:
            candidate = {"path": path, "brightness": None}
            formats = list_formats(remote, path)
            candidate.update(formats=formats, mjpg_1280x800=offers(formats, "MJPG", 1280, 800))
            if version:
                _, out, err = remote.run(remote_mod.capture_command(config, path, None), stdin=script)
                reply = remote_mod.last_json_line(out) or {"error": err.strip()[-300:] or "no reply"}
                candidate["brightness"] = reply.get("brightness")
                if "error" in reply:
                    candidate["error"] = reply["error"]
                if reply.get("controls_failed"):
                    candidate["controls_failed"] = reply["controls_failed"]
            candidates.append(candidate)
    finally:
        remote.close()
    session_mod.log(log_folder, TOOL, f"candidates: {candidates}")
    result = {
        "host": args.host or config["transfer"]["pi_host"],
        "candidates": candidates,
        "configured": {cam: entry["path"] for cam, entry in calibration["cameras"].items()},
    }
    if version:
        result["pi_opencv_version"] = version
    else:
        result.update(missing_opencv=True, owner_command=remote_mod.INSTALL_OPENCV)
    if any(c["formats"] is None for c in candidates):
        result.update(missing_v4l2_ctl=True, owner_command_v4l2=INSTALL_V4L2)
    result["camera_lock_changed"] = False
    return EXIT_OK, result


def main(argv: list[str] | None = None, connect: remote_mod.Connect = remote_mod.ParamikoRemote) -> int:
    parser = make_parser(TOOL, "Find the cameras on the Pi.", session="optional", host=True)
    parser.add_argument("--set", action="append", default=[], metavar="CAM=PATH",
                        help="write a camera path to config (needs --confirm)")
    parser.add_argument("--confirm", action="store_true", help="the owner approved the paths")
    return run_cli(TOOL, parser, partial(run, connect=connect), argv)


if __name__ == "__main__":
    raise SystemExit(main())
