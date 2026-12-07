"""SSH/SFTP access to the Pi for the calibration tools. Key file only, never a password.

The paramiko class itself is `pc.pull_photos.ParamikoRemote` (one class for the repo since
2026-11-22); this module adds the write rules and the capture-script helpers.

Writes on the Pi are limited to `calibration.pi_script_path` and paths under
`calibration.pi_calib_dir`; `check_writable` enforces it. Nothing is ever deleted there.
"""

import json
import shlex
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from calib.common import EXIT_BAD_CONFIG, EXIT_UNREACHABLE, ToolError
from pc.pull_photos import ParamikoRemote, UnreachableError


class Remote(Protocol):
    """What the calibration tools need from the Pi."""

    def run(self, command: str, stdin: bytes | None = None) -> tuple[int, str, str]:
        """Run a command; return (exit status, stdout, stderr)."""

    def exists(self, path: str) -> bool: ...

    def mkdir(self, path: str) -> None: ...

    def upload(self, local_path: Path, remote_path: str) -> None: ...

    def download(self, remote_path: str, local_path: Path) -> None: ...

    def close(self) -> None: ...


__all__ = ["Connect", "ParamikoRemote", "Remote", "check_writable", "open_remote"]

Connect = Callable[[str, str, str], Remote]


def open_remote(config: dict, host: str | None, connect: Connect = ParamikoRemote) -> Remote:
    """Connect to the Pi (`host` overrides `transfer.pi_host`). ToolError 2 when unreachable."""
    transfer = config["transfer"]
    if not transfer["ssh_key_path"]:
        raise ToolError(EXIT_BAD_CONFIG, "transfer.ssh_key_path is not set in the PC's config/config.json")
    target = host or transfer["pi_host"]
    try:
        return connect(target, transfer["pi_user"], transfer["ssh_key_path"])
    except (UnreachableError, OSError) as exc:
        raise ToolError(
            EXIT_UNREACHABLE, f"Pi unreachable ({target}): {exc}", host=target,
            hint="ask the owner for the Pi's IP address (hostname -I on the Pi) and retry with --host",
        ) from exc


def check_writable(config: dict, remote_path: str) -> None:
    """Refuse any write on the Pi outside the two allowed places."""
    calibration = config["calibration"]
    folder = calibration["pi_calib_dir"].rstrip("/")
    allowed = (remote_path == calibration["pi_script_path"] or remote_path == folder
               or remote_path.startswith(folder + "/"))
    if not allowed or ".." in remote_path.split("/"):
        raise ToolError(EXIT_BAD_CONFIG, f"write outside the allowed Pi paths refused: {remote_path}")


def parent(remote_path: str) -> str:
    return remote_path.rstrip("/").rsplit("/", 1)[0] or "/"


def last_json_line(text: str) -> dict | None:
    """The capture script prints one JSON line; drivers may print noise before it."""
    for line in reversed(text.strip().splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def capture_command(config: dict, device: str, out: str | None, script: str = "-") -> str:
    """Command line for `pi/calib_capture.py` (`script="-"`: the script is sent on stdin)."""
    capture = config["calibration"]["capture"]
    parts = ["python3", script, "--device", device, "--width", str(capture["width"]),
             "--height", str(capture["height"]), "--fourcc", capture["fourcc"],
             "--warmup", str(capture["warmup_frames"])]
    if out:
        parts += ["--out", out]
    return " ".join(shlex.quote(part) for part in parts)


def opencv_version(remote: Remote) -> str | None:
    """OpenCV version of the Pi's `python3`, or None when `import cv2` fails."""
    status, out, _ = remote.run('python3 -c "import cv2; print(cv2.__version__)"')
    return out.strip() if status == 0 and out.strip() else None


INSTALL_OPENCV = "sudo apt install -y python3-opencv"
