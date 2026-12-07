import json
import shlex
from pathlib import Path

import calib_synth as synth
import cv2
import numpy as np
import pytest

from calib import deploy_capture, find_cameras, new_session, remote_capture
from calib import remote as remote_mod
from calib.common import ToolError
from pc.pull_photos import UnreachableError

HOME = "/home/gusdn/homefarm"
SCRIPT = f"{HOME}/calib_capture.py"
PI_CALIB = f"{HOME}/data/calib"
# `v4l2-ctl --list-formats-ext` as an OV9726-like camera might print it (made-up list)
FORMATS_720 = """ioctl: VIDIOC_ENUM_FMT
	Type: Video Capture

	[0]: 'MJPG' (Motion-JPEG, compressed)
		Size: Discrete 1280x720
			Interval: Discrete 0.033s (30.000 fps)
		Size: Discrete 640x480
			Interval: Discrete 0.033s (30.000 fps)
	[1]: 'YUYV' (YUYV 4:2:2)
		Size: Discrete 1280x800
			Interval: Discrete 0.100s (10.000 fps)
"""
FORMATS_800 = FORMATS_720.replace("Size: Discrete 640x480", "Size: Discrete 1280x800")
CAM_PATHS = {
    "cam01": "/dev/v4l/by-path/platform-usb-0:1.1:1.0-video-index0",
    "cam02": "/dev/v4l/by-path/platform-usb-0:1.2:1.0-video-index0",
}


class FakePi:
    """In-memory stand-in for the Pi: folders, files, two cameras. No network."""

    def __init__(self, frames: dict[str, np.ndarray] | None = None, opencv: str | None = "4.10.0",
                 folders: tuple[str, ...] = (HOME, f"{HOME}/data"), files: dict | None = None,
                 formats: dict[str, str] | None = None, v4l2: bool = True) -> None:
        self.frames = frames or {}  # device path -> image the camera sees
        self.formats = formats or {}  # device path -> `v4l2-ctl --list-formats-ext` text
        self.v4l2 = v4l2
        self.opencv = opencv
        self.folders = set(folders)
        self.files: dict[str, bytes] = dict(files or {})
        self.commands: list[str] = []
        self.stdin: list[bytes | None] = []
        self.written: list[str] = []  # every path created or replaced on the Pi
        self.closed = False

    def run(self, command: str, stdin: bytes | None = None) -> tuple[int, str, str]:
        self.commands.append(command)
        self.stdin.append(stdin)
        if command.startswith("ls -1 "):
            return (0, "\n".join(self.frames) + "\n", "") if self.frames else (2, "", "ls: no match")
        if command.startswith("v4l2-ctl "):
            if not self.v4l2:
                return 127, "", "v4l2-ctl: command not found"
            return 0, self.formats.get(shlex.split(command)[-1], FORMATS_720), ""
        if "import cv2" in command:
            return (0, self.opencv + "\n", "") if self.opencv else (1, "", "ModuleNotFoundError: cv2")
        words = shlex.split(command)
        assert words[0] == "python3" and (words[1] == "-") == (stdin is not None)
        options = dict(zip(words[2::2], words[3::2]))
        frame = self.frames[options["--device"]]
        out = options.get("--out")
        if out:
            self.files[out] = cv2.imencode(".jpg", frame)[1].tobytes()
            self.written.append(out)
        reply = {"file": out, "bytes": len(self.files[out]) if out else None, "width": frame.shape[1],
                 "height": frame.shape[0], "brightness": round(float(frame.mean()), 1),
                 "controls_set": ["auto_focus"], "controls_failed": ["auto_exposure"]}
        return 0, "[ WARN] driver noise\n" + json.dumps(reply) + "\n", ""

    def exists(self, path: str) -> bool:
        return path in self.folders or path in self.files

    def mkdir(self, path: str) -> None:
        self.folders.add(path)
        self.written.append(path)

    def upload(self, local_path: Path, remote_path: str) -> None:
        self.files[remote_path] = Path(local_path).read_bytes()
        self.written.append(remote_path)

    def download(self, remote_path: str, local_path: Path) -> None:
        Path(local_path).write_bytes(self.files[remote_path])

    def close(self) -> None:
        self.closed = True


def _connect(pi: FakePi, seen: list | None = None):
    def connect(host, user, key_path):
        if seen is not None:
            seen.append((host, user, key_path))
        return pi
    return connect


def _unreachable(host, user, key_path):
    raise UnreachableError("timed out")


def _frames(pairs) -> dict[str, np.ndarray]:
    return {CAM_PATHS["cam01"]: pairs[0][0], CAM_PATHS["cam02"]: pairs[0][1]}


def _config_with_paths(tmp_path) -> Path:
    return synth.write_config(tmp_path, cameras={cam: {"path": path} for cam, path in CAM_PATHS.items()})


def _session(config_path, mode="intrinsics") -> tuple[str, Path]:
    _, result = synth.call(new_session, ["--config", config_path, "--mode", mode, "--square-mm", 35,
                                         "--mount-state", "mounted" if mode == "stereo" else "unmounted"])
    return result["session_id"], Path(result["folder"])


@pytest.mark.parametrize("tool, extra", [
    (find_cameras, []),
    (deploy_capture, []),
    (remote_capture, ["--cams", "cam01"]),
])
def test_unreachable_host_is_exit_2(tmp_path, tool, extra):
    config_path = _config_with_paths(tmp_path)
    if tool is remote_capture:
        extra = extra + ["--session", _session(config_path)[0]]
    code, result = synth.call(tool, ["--config", config_path, *extra], connect=_unreachable)
    assert code == 2 and result["ok"] is False and "--host" in result["hint"]
    assert result["host"] == "cleverfarm.local"


def test_host_override_and_key_only_login(config_path, pairs):
    seen = []
    pi = FakePi(_frames(pairs))
    code, result = synth.call(find_cameras, ["--config", config_path, "--host", "192.168.43.7"],
                              connect=_connect(pi, seen))
    assert code == 0 and result["host"] == "192.168.43.7"
    assert seen == [("192.168.43.7", "gusdn", "C:/nowhere/test_key")] and pi.closed


def test_missing_ssh_key_path_is_exit_4(tmp_path):
    config_path = synth.write_config(tmp_path)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["transfer"]["ssh_key_path"] = None
    config_path.write_text(json.dumps(config), encoding="utf-8")
    code, _ = synth.call(find_cameras, ["--config", config_path], connect=_unreachable)
    assert code == 4


def test_find_cameras_reports_brightness_and_writes_nothing_on_the_pi(config_path, pairs):
    frames = _frames(pairs)
    frames[CAM_PATHS["cam02"]] = np.zeros_like(pairs[0][1])  # the owner covers this lens
    pi = FakePi(frames)
    code, result = synth.call(find_cameras, ["--config", config_path], connect=_connect(pi))
    assert code == 0 and result["pi_opencv_version"] == "4.10.0"
    assert [c["path"] for c in result["candidates"]] == sorted(CAM_PATHS.values())
    bright, dark = (c["brightness"] for c in result["candidates"])
    assert bright > 50 and dark == 0
    assert pi.written == [] and pi.files == {}
    captures = [(c, s) for c, s in zip(pi.commands, pi.stdin) if c.startswith("python3 - ")]
    assert len(captures) == 2 and all(b"def capture" in s and "--out" not in c for c, s in captures)


def test_find_cameras_reports_formats_and_1280x800_mjpg(config_path, pairs):
    assert find_cameras.parse_formats(FORMATS_720) == [
        {"fourcc": "MJPG", "sizes": ["1280x720", "640x480"]}, {"fourcc": "YUYV", "sizes": ["1280x800"]}]
    pi = FakePi(_frames(pairs), formats={CAM_PATHS["cam02"]: FORMATS_800})
    before = json.loads(Path(config_path).read_text(encoding="utf-8"))["camera_lock"]
    code, result = synth.call(find_cameras, ["--config", config_path], connect=_connect(pi))
    by_path = {c["path"]: c for c in result["candidates"]}
    assert code == 0 and by_path[CAM_PATHS["cam01"]]["mjpg_1280x800"] is False  # 1280x800 only as YUYV
    assert by_path[CAM_PATHS["cam02"]]["mjpg_1280x800"] is True
    assert result["camera_lock_changed"] is False and "missing_v4l2_ctl" not in result
    assert json.loads(Path(config_path).read_text(encoding="utf-8"))["camera_lock"] == before
    assert pi.written == []
    no_tool = FakePi(_frames(pairs), v4l2=False)
    code, result = synth.call(find_cameras, ["--config", config_path], connect=_connect(no_tool))
    assert code == 0 and result["missing_v4l2_ctl"] is True
    assert result["owner_command_v4l2"] == "sudo apt install -y v4l-utils"
    assert [c["mjpg_1280x800"] for c in result["candidates"]] == [None, None]


def test_find_cameras_without_opencv_on_the_pi(config_path, pairs):
    pi = FakePi(_frames(pairs), opencv=None)
    code, result = synth.call(find_cameras, ["--config", config_path], connect=_connect(pi))
    assert code == 0 and result["missing_opencv"] is True
    assert result["owner_command"] == "sudo apt install -y python3-opencv"
    assert [c["brightness"] for c in result["candidates"]] == [None, None]
    assert not any("sudo" in command for command in pi.commands)


def test_find_cameras_without_cameras_is_exit_3(config_path):
    code, _ = synth.call(find_cameras, ["--config", config_path], connect=_connect(FakePi()))
    assert code == 3


def test_camera_paths_are_written_only_with_confirm(config_path):
    argv = ["--config", config_path, "--set", f"cam01={CAM_PATHS['cam01']}",
            "--set", f"cam02={CAM_PATHS['cam02']}"]
    code, result = synth.call(find_cameras, argv, connect=_unreachable)  # no connection is made
    assert code == 4 and result["would_set"] == CAM_PATHS
    cameras = json.loads(config_path.read_text(encoding="utf-8"))["calibration"]["cameras"]
    assert cameras["cam01"]["path"] is None

    code, result = synth.call(find_cameras, argv + ["--confirm"], connect=_unreachable)
    assert code == 0 and result["configured"] == CAM_PATHS
    cameras = json.loads(config_path.read_text(encoding="utf-8"))["calibration"]["cameras"]
    assert {cam: entry["path"] for cam, entry in cameras.items()} == CAM_PATHS


def test_deploy_copies_the_script_and_reports_opencv(config_path):
    pi = FakePi()
    code, result = synth.call(deploy_capture, ["--config", config_path], connect=_connect(pi))
    assert code == 0 and result == {**result, "deployed": SCRIPT, "pi_opencv_version": "4.10.0"}
    assert pi.written == [SCRIPT] and b"def capture" in pi.files[SCRIPT] and pi.closed


def test_deploy_reports_missing_opencv(config_path):
    pi = FakePi(opencv=None)
    code, result = synth.call(deploy_capture, ["--config", config_path], connect=_connect(pi))
    assert code == 0 and result["missing_opencv"] is True and "pi_opencv_version" not in result
    assert result["owner_command"] == "sudo apt install -y python3-opencv"


def test_deploy_without_home_folder_is_exit_3(config_path):
    pi = FakePi(folders=())
    code, result = synth.call(deploy_capture, ["--config", config_path], connect=_connect(pi))
    assert code == 3 and result["owner_command"] == f"mkdir -p {HOME}" and pi.written == []


def test_remote_capture_pulls_checks_and_records(tmp_path, pairs):
    config_path = _config_with_paths(tmp_path)
    session_id, folder = _session(config_path)
    pi = FakePi(_frames(pairs), files={SCRIPT: b"script"})
    code, result = synth.call(remote_capture, ["--config", config_path, "--session", session_id,
                                               "--cams", "cam01"], connect=_connect(pi))
    assert code == 0 and result["index"] == 1 and result["accepted"] is True
    image = result["images"][0]
    assert image["cam"] == "cam01" and image["verdict"] == "ok" and image["corners"] >= 12
    assert image["file"] == "images/cam01/001.jpg" and (folder / image["file"]).stat().st_size > 0
    assert image["controls_failed"] == ["auto_exposure"]
    assert result["accepted_total"] == 1 and result["needed"] == 15 and result["next_advice"]
    # writes on the Pi stay under the calibration data folder
    remote_file = f"{PI_CALIB}/{session_id}/cam01_001.jpg"
    assert pi.written == [PI_CALIB, f"{PI_CALIB}/{session_id}", remote_file]
    assert SCRIPT in pi.commands[-1] and CAM_PATHS["cam01"] in pi.commands[-1]
    session = json.loads((folder / "session.json").read_text(encoding="utf-8"))
    assert len(session["captures"]) == 1

    code, result = synth.call(remote_capture, ["--config", config_path, "--session", session_id,
                                               "--cams", "cam01"], connect=_connect(pi))
    assert code == 0 and result["index"] == 2 and f"{PI_CALIB}/{session_id}/cam01_002.jpg" in pi.files


def test_remote_capture_stereo_takes_both_cameras(tmp_path, pairs):
    config_path = _config_with_paths(tmp_path)
    session_id, _ = _session(config_path, mode="stereo")
    pi = FakePi(_frames(pairs), files={SCRIPT: b"script"})
    code, result = synth.call(remote_capture, ["--config", config_path, "--session", session_id,
                                               "--cams", "cam01"], connect=_connect(pi))
    assert code == 4  # a stereo pose needs both cameras

    code, result = synth.call(remote_capture, ["--config", config_path, "--session", session_id,
                                               "--cams", "cam01,cam02"], connect=_connect(pi))
    assert code == 0 and result["accepted"] is True and result["common_corners"] >= 12
    assert [image["cam"] for image in result["images"]] == ["cam01", "cam02"]
    assert result["needed"] == 20


def test_remote_capture_reports_a_rejected_image_with_exit_0(tmp_path, pairs):
    config_path = _config_with_paths(tmp_path)
    session_id, _ = _session(config_path)
    blank = np.full_like(pairs[0][0], synth.BACKGROUND)
    pi = FakePi({CAM_PATHS["cam01"]: blank}, files={SCRIPT: b"script"})
    code, result = synth.call(remote_capture, ["--config", config_path, "--session", session_id,
                                               "--cams", "cam01"], connect=_connect(pi))
    assert code == 0 and result["accepted"] is False and result["images"][0]["verdict"] == "no_board"
    assert result["accepted_total"] == 0


def test_remote_capture_without_deployed_script_is_exit_3(tmp_path, pairs):
    config_path = _config_with_paths(tmp_path)
    session_id, _ = _session(config_path)
    pi = FakePi(_frames(pairs))
    code, result = synth.call(remote_capture, ["--config", config_path, "--session", session_id,
                                               "--cams", "cam01"], connect=_connect(pi))
    assert code == 3 and "deploy_capture" in result["fix"] and pi.written == []


def test_remote_capture_without_camera_path_is_exit_4(config_path):
    session_id, _ = _session(config_path)
    code, result = synth.call(remote_capture, ["--config", config_path, "--session", session_id,
                                               "--cams", "cam01"], connect=_unreachable)
    assert code == 4 and "find_cameras" in result["error"]


@pytest.mark.parametrize("path", ["/home/gusdn/.bashrc", f"{HOME}/data/images/x.jpg",
                                  f"{PI_CALIB}/../images/x.jpg", f"{PI_CALIB}x/file.jpg"])
def test_writes_outside_the_allowed_pi_paths_are_refused(config_path, path):
    config = json.loads(config_path.read_text(encoding="utf-8"))
    with pytest.raises(ToolError):
        remote_mod.check_writable(config, path)
    remote_mod.check_writable(config, SCRIPT)
    remote_mod.check_writable(config, f"{PI_CALIB}/session/cam01_001.jpg")


def test_pi_capture_script_with_a_fake_camera(tmp_path, monkeypatch, capsys):
    from pi import calib_capture

    class FakeCamera:
        refused = (cv2.CAP_PROP_AUTO_EXPOSURE,)
        reads = 0

        def __init__(self, device, backend):
            self.values = {}

        def isOpened(self):
            return True

        def set(self, prop, value):
            if prop in self.refused:
                return False
            self.values[prop] = value
            return True

        def get(self, prop):
            return self.values.get(prop, -1)

        def read(self):
            FakeCamera.reads += 1
            return True, np.full((720, 1280, 3), 80, np.uint8)

        def release(self):
            pass

    monkeypatch.setattr(calib_capture.cv2, "VideoCapture", FakeCamera)
    out = tmp_path / "cam01_001.jpg"
    code = calib_capture.main(["--device", CAM_PATHS["cam01"], "--width", "1280", "--height", "720",
                               "--fourcc", "MJPG", "--warmup", "20", "--out", str(out)])
    reply = json.loads(capsys.readouterr().out)
    assert code == 0 and FakeCamera.reads == 21
    assert reply["file"] == str(out) and reply["bytes"] == out.stat().st_size > 0
    assert (reply["width"], reply["height"]) == (1280, 720) and reply["brightness"] == 80.0
    assert reply["controls_set"] == ["auto_focus", "auto_white_balance"]
    assert reply["controls_failed"] == ["auto_exposure"]

    code = calib_capture.main(["--device", "x", "--width", "640", "--height", "480",
                               "--fourcc", "MJPG", "--warmup", "0"])
    assert code == 1 and "wanted 640x480" in json.loads(capsys.readouterr().out)["error"]
