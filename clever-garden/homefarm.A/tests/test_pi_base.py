"""Prompt 02 (2026-11-22): clock encoding, USB camera with a mocked cv2, capture_all, deploy helpers.

No hardware: cv2.VideoCapture is replaced by a fake; `v4l2-ctl` by a fake runner. Device paths,
control values and frames are made-up test inputs.
"""

import copy
import hashlib
import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import ClassVar

import cv2
import numpy as np
import pytest

from pi import capture as capture_mod
from pi import clock
from pi.config_loader import ConfigError
from pi.deploy import crontab_lines, make_pi_config
from pi.hw.real import UsbCamera

EXAMPLE = Path(__file__).resolve().parent.parent / "config" / "config.example.json"
DEV = {"cam01": "/dev/v4l/by-path/platform-usb-0:1.1:1.0-video-index0",
       "cam02": "/dev/v4l/by-path/platform-usb-0:1.2:1.0-video-index0"}
KST = timezone(timedelta(hours=9))


def example() -> dict:
    return copy.deepcopy(json.loads(EXAMPLE.read_text(encoding="utf-8")))


def with_paths() -> dict:
    config = example()
    for cam, path in DEV.items():
        config["calibration"]["cameras"][cam]["path"] = path
    return config


# -- clock ---------------------------------------------------------------------------------


@pytest.mark.parametrize("text, want", [("yes\n", 1), ("no\n", 0), ("", 0), ("  YES  ", 1), (None, 0),
                                        ("Failed to connect to bus", 0)])
def test_clock_synced_parses_timedatectl(text, want):
    assert clock.parse_ntp_synchronized(text) == want


def test_clock_synced_on_the_pi_and_on_the_pc():
    def run(stdout, code=0):
        return lambda *a, **k: subprocess.CompletedProcess(a, code, stdout=stdout, stderr="")

    assert clock.clock_synced(run("yes\n"), platform="linux") == 1
    assert clock.clock_synced(run("no\n"), platform="linux") == 0
    assert clock.clock_synced(run("yes\n", code=1), platform="linux") == 0

    def missing(*a, **k):
        raise FileNotFoundError("timedatectl")

    assert clock.clock_synced(missing, platform="linux") == 0
    assert clock.clock_synced(missing, platform="win32") == 1  # PC: always synced


def test_one_clock_encoding_everywhere():
    # every writer takes pi.clock.clock_synced (int 0/1); the old yes/no/unknown helper is gone
    import scan.run as scan_run
    from pi import main, sensor
    from pi.hw import dc_rail

    assert not hasattr(scan_run, "clock_state")
    for module in (scan_run, main, sensor, dc_rail):
        assert module.clock_synced is clock.clock_synced


# -- UsbCamera with a mocked cv2 -----------------------------------------------------------


class FakeCap:
    """cv2.VideoCapture stand-in: stores properties; `refuse` props cannot be set."""

    refuse: ClassVar[set] = set()
    opened: ClassVar[list] = []
    present: ClassVar[set] = set(DEV.values())

    def __init__(self, device, api=None):
        self.device = device
        self.props = {cv2.CAP_PROP_AUTOFOCUS: 1, cv2.CAP_PROP_AUTO_WB: 1, cv2.CAP_PROP_AUTO_EXPOSURE: 3,
                      cv2.CAP_PROP_EXPOSURE: 100, cv2.CAP_PROP_WB_TEMPERATURE: 4600, cv2.CAP_PROP_GAIN: 0}
        self.released = False
        FakeCap.opened.append(self)

    def isOpened(self):
        return self.device in self.present

    def set(self, prop, value):
        if prop in self.refuse:
            return False
        self.props[prop] = value
        return True

    def get(self, prop):
        return self.props.get(prop, -1)

    def read(self):
        w = int(self.props.get(cv2.CAP_PROP_FRAME_WIDTH, 640))
        h = int(self.props.get(cv2.CAP_PROP_FRAME_HEIGHT, 480))
        return True, np.full((h, w, 3), 90, np.uint8)

    def release(self):
        self.released = True


@pytest.fixture
def fake_cv2(monkeypatch):
    FakeCap.refuse, FakeCap.opened = set(), []
    monkeypatch.setattr(cv2, "VideoCapture", FakeCap)
    return FakeCap


def test_usb_camera_forces_the_geometry_from_camera_lock(fake_cv2):
    camera = UsbCamera("cam01", with_paths())
    frame = camera.capture()
    cap = fake_cv2.opened[-1]
    assert cap.device == DEV["cam01"] and cap.released
    assert cap.props[cv2.CAP_PROP_FOURCC] == cv2.VideoWriter_fourcc(*"MJPG")
    assert (cap.props[cv2.CAP_PROP_FRAME_WIDTH], cap.props[cv2.CAP_PROP_FRAME_HEIGHT]) == (1280, 720)
    assert frame.shape == (720, 1280, 3)
    assert cap.props[cv2.CAP_PROP_AUTOFOCUS] == 0 and cap.props[cv2.CAP_PROP_AUTO_EXPOSURE] == 1
    controls = camera.get_controls()
    assert controls["width"] == 1280 and controls["fourcc"] == "MJPG" and controls["auto_exposure"] is False


def test_usb_camera_reports_refused_controls_after_the_v4l2_fallback(fake_cv2):
    fake_cv2.refuse = {cv2.CAP_PROP_WB_TEMPERATURE, cv2.CAP_PROP_GAIN}
    calls = []

    def v4l2(args, **kwargs):  # accepts gain, refuses white balance
        calls.append(args[-1])
        return subprocess.CompletedProcess(args, 0 if "gain=" in args[-1] else 1, "", "")

    camera = UsbCamera("cam02", with_paths(), run=v4l2)
    reply = camera.set_controls({"exposure": 156, "white_balance": 5000, "gain": 2})
    assert reply == {"accepted": ["exposure", "gain"], "refused": ["white_balance"]}
    assert "--set-ctrl=gain=2" in calls and "--set-ctrl=white_balance_temperature=5000" in calls
    camera.capture()
    assert fake_cv2.opened[-1].props[cv2.CAP_PROP_EXPOSURE] == 156.0  # remembered for every open


def test_usb_camera_refuses_a_null_or_conflicting_path(fake_cv2):
    with pytest.raises(ConfigError, match="calibration.cameras.cam01.path"):
        UsbCamera("cam01", example())
    config = with_paths()
    config["capture"]["cameras"]["cam01"]["path"] = "/dev/v4l/by-path/other"
    with pytest.raises(ConfigError, match="capture.cameras.cam01.path"):
        UsbCamera("cam01", config)
    fake_cv2.present = set()
    with pytest.raises(RuntimeError, match="cannot open camera"):
        UsbCamera("cam01", with_paths()).capture()
    fake_cv2.present = set(DEV.values())


def test_usb_camera_refuses_a_frame_of_the_wrong_size(fake_cv2):
    fake_cv2.refuse = {cv2.CAP_PROP_FRAME_HEIGHT}  # the driver keeps its own height
    with pytest.raises(RuntimeError, match="camera_lock wants 1280x720"):
        UsbCamera("cam01", with_paths()).capture()


# -- capture_all ---------------------------------------------------------------------------


class StillCamera:
    def __init__(self, value):
        self.value, self.controls = value, []

    def capture(self):
        return np.full((72, 128, 3), self.value, np.uint8)

    def set_controls(self, values):
        self.controls.append(values)
        return {"accepted": list(values), "refused": ["gain"]}


def test_capture_all_keeps_the_other_image_when_one_camera_is_missing(tmp_path):
    config = example()
    config["photometric"]["cam01"].update(exposure=156, gain=0)
    stamp = datetime(2026, 11, 22, 12, 0, tzinfo=KST)
    cam01 = StillCamera(120)
    cameras = {"cam01": cam01, "cam02": ConfigError("fill: calibration.cameras.cam02.path")}
    out = capture_mod.capture_all(config, tmp_path / "images", cameras, now=lambda: stamp)
    assert out["flags"] == ["cam_missing"] and out["missing"] == ["cam02"]
    assert "calibration.cameras.cam02.path" in out["errors"]["cam02"]
    [image] = out["images"]
    saved = tmp_path / "images" / "cam01_20261122_1200.jpg"
    assert image["file"] == saved.name and image["sha256"] == hashlib.sha256(saved.read_bytes()).hexdigest()
    assert cam01.controls[0]["exposure"] == 156 and out["controls_refused"] == {"cam01": ["gain"]}
    path = capture_mod.write_capture_json(config, out, tmp_path / "captures", synced=lambda: 0)
    body = json.loads(path.read_text(encoding="utf-8"))
    assert path.name == "capture_20261122_1200.json" and body["clock_synced"] == 0
    assert body["flags"] == ["cam_missing"] and body["images"] == out["images"]
    again = capture_mod.capture_all(config, tmp_path / "images", {"cam01": StillCamera(1), "cam02": None},
                                    now=lambda: stamp)
    assert again["errors"]["cam01"] == "file_exists" and saved.read_bytes()  # never overwritten
    with pytest.raises(FileExistsError):
        capture_mod.write_capture_json(config, out, tmp_path / "captures")


# -- deploy helpers ------------------------------------------------------------------------


def test_make_pi_config_creates_then_only_adds_missing_keys(tmp_path):
    app = tmp_path / "app"
    (app / "config").mkdir(parents=True)
    (app / "config" / "config.example.json").write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    first = make_pi_config.make(app, Path("/home/gusdn/homefarm/data"))
    config = json.loads((app / "config" / "config.json").read_text(encoding="utf-8"))
    assert first["created"] and config["runtime"]["mode"] == "pi"
    assert config["scan"]["root"] == "/home/gusdn/homefarm/data/scans" and config["transfer"]["ssh_key_path"] is None
    config["motion"]["dc"]["duty"] = 0.45  # owner value on the Pi
    del config["mosaic"]
    (app / "config" / "config.json").write_text(json.dumps(config), encoding="utf-8")
    second = make_pi_config.make(app, Path("/home/gusdn/homefarm/data"))
    after = json.loads((app / "config" / "config.json").read_text(encoding="utf-8"))
    assert not second["created"] and second["added"] == ["mosaic"] and after["motion"]["dc"]["duty"] == 0.45
    assert make_pi_config.make(app, Path("/x"))["added"] == []  # converges


def test_crontab_lines_follow_the_config():
    config = example()
    config["capture"]["times"] = ["09:30", "17:30"]
    config["sensors"]["interval_min"] = 15
    text = "\n".join(crontab_lines.lines(config))
    assert "*/15 * * * * cd /home/gusdn/homefarm/app && /home/gusdn/homefarm/venv/bin/python -m pi.main --sensor-only" in text
    assert "30 9 * * * cd" in text and "30 17 * * * cd" in text
    assert "# 0 * * * * /home/gusdn/shoot.sh" in text and "\n0 * * * * /home/gusdn/shoot.sh" not in text
    example_file = (EXAMPLE.parent.parent / "pi" / "cron" / "crontab.example").read_text(encoding="utf-8")
    for line in crontab_lines.lines(example())[1:]:
        assert line in example_file  # the committed example matches the example config


def test_deploy_files_exist_and_config_txt_has_one_source():
    deploy = EXAMPLE.parent.parent / "pi" / "deploy"
    apt = [x for x in (deploy / "apt-packages.txt").read_text(encoding="utf-8").splitlines() if x and x[0] != "#"]
    assert apt == ["python3-opencv", "python3-venv", "i2c-tools", "v4l-utils", "python3-lgpio", "python3-gpiozero"]
    lines = (deploy / "config_txt_lines.txt").read_text(encoding="utf-8")
    assert "dtoverlay=pwm-2chan,pin=18,func=2,pin2=19,func2=2" in lines
    setup_doc = (EXAMPLE.parent.parent / "docs" / "pi_setup_hw.md").read_text(encoding="utf-8")
    assert "dtoverlay=pwm-2chan" not in setup_doc and "config_txt_lines.txt" in setup_doc
