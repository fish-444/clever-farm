"""Copy the capture script to the Pi and check that OpenCV is there.

Writes exactly one file on the Pi: `calibration.pi_script_path` (replaced when it exists).
Output: JSON `deployed`, `pi_opencv_version` or `missing_opencv` with the install command the
owner must run (it needs sudo; this tool never runs it).
On failure: Pi unreachable -> exit code 2; the folder of the script path is missing -> exit code 3.

Use: python -m calib.deploy_capture --config config/config.json [--host <ip>] [--session <id>]
"""

from functools import partial

from calib import remote as remote_mod
from calib import session as session_mod
from calib.common import (
    EXIT_OK,
    EXIT_REMOTE_MISSING,
    ToolError,
    load,
    make_parser,
    run_cli,
)
from calib.find_cameras import CAPTURE_SCRIPT

TOOL = "deploy_capture"


def run(args, connect: remote_mod.Connect = remote_mod.ParamikoRemote) -> tuple[int, dict]:
    config = load(args.config)
    target = config["calibration"]["pi_script_path"]
    remote_mod.check_writable(config, target)
    log_folder = (session_mod.session_dir(config, args.session) if args.session
                  else session_mod.session_root(config))
    remote = remote_mod.open_remote(config, args.host, connect)
    try:
        folder = remote_mod.parent(target)
        if not remote.exists(folder):
            raise ToolError(EXIT_REMOTE_MISSING, f"folder not found on the Pi: {folder}",
                            owner_command=f"mkdir -p {folder}")
        remote.upload(CAPTURE_SCRIPT, target)
        version = remote_mod.opencv_version(remote)
    finally:
        remote.close()
    session_mod.log(log_folder, TOOL, f"deployed {target}, Pi OpenCV: {version}")
    result = {"deployed": target}
    if version:
        result["pi_opencv_version"] = version
    else:
        result.update(missing_opencv=True, owner_command=remote_mod.INSTALL_OPENCV)
    return EXIT_OK, result


def main(argv: list[str] | None = None, connect: remote_mod.Connect = remote_mod.ParamikoRemote) -> int:
    parser = make_parser(TOOL, "Deploy the capture script to the Pi.", session="optional", host=True)
    return run_cli(TOOL, parser, partial(run, connect=connect), argv)


if __name__ == "__main__":
    raise SystemExit(main())
