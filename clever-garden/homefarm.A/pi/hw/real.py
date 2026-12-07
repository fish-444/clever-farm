"""Real hardware for the Pi (`runtime.mode = "pi"`), step-1 wiring of 2026-11-21 (D31-D37) and the USB cameras.

Hardware libraries (smbus2, gpiozero, cv2.VideoCapture on devices) must be imported
INSIDE the methods, never at module top, so this file imports on any machine.
The servo driver lives in pi/hw/led_tilt.py, the ultrasonic sensor in pi/hw/water_level.py,
the rail drive in pi/hw/dc_rail.py.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from pi.config_loader import ConfigError
from pi.hw.base import Camera, LampSwitch, TempHumSensor

if TYPE_CHECKING:
    import numpy as np


class UsbCamera(Camera):
    """USB camera opened by its /dev/v4l/by-path/... device path (OV9726, D31).

    One implementation with the calibration script: the camera calls come from
    pi/calib_capture.py (standard library + cv2 only, so it still deploys alone).
    Path: `calibration.cameras.<cam>.path` (set by `calib.find_cameras --set --confirm`); a
    different non-null `capture.cameras.<cam>.path` is refused as a conflict.
    Geometry forced from `camera_lock.<cam>` (fourcc, width, height) and
    `calibration.capture.warmup_frames`. Each capture opens the camera, sets the geometry, turns
    autofocus / auto white balance / auto exposure off, applies the controls given to
    `set_controls`, grabs the warm-up frames and one frame, and closes it again (the two cameras
    never stream at once). `refused` lists the controls the driver did not accept (OpenCV first,
    then `v4l2-ctl`).
    """

    def __init__(self, cam: str, config: dict, run: Callable[..., object] | None = None) -> None:
        self.cam = cam
        path = (config["calibration"]["cameras"].get(cam) or {}).get("path")
        if not path:
            raise ConfigError(f"config value not set (null), fill: calibration.cameras.{cam}.path "
                              "(python -m calib.find_cameras, then --set ... --confirm)")
        other = (config.get("capture", {}).get("cameras", {}).get(cam) or {}).get("path")
        if other and other != path:
            raise ConfigError(f"capture.cameras.{cam}.path ({other}) differs from "
                              f"calibration.cameras.{cam}.path ({path}); keep one (set it to null)")
        lock = config["camera_lock"][cam]
        self.path = path
        self.width, self.height, self.fourcc = int(lock["width"]), int(lock["height"]), lock["fourcc"]
        self.warmup = int(config["calibration"]["capture"]["warmup_frames"])
        self._run = run
        self._wanted: dict = {}
        self.refused: list[str] = []
        self.manual_failed: list[str] = []

    def _open(self):
        import subprocess

        from pi import calib_capture as cc

        cap = cc.open_camera(self.path, self.width, self.height, self.fourcc)
        _, self.manual_failed = cc.set_manual(cap)
        _, self.refused = cc.set_controls(cap, self._wanted, self.path, self._run or subprocess.run)
        return cap, cc

    def capture(self) -> np.ndarray:
        cap, cc = self._open()
        try:
            frame = cc.grab(cap, self.warmup, self.path)
        finally:
            cap.release()
        if (frame.shape[1], frame.shape[0]) != (self.width, self.height):
            raise RuntimeError(f"{self.cam} gave {frame.shape[1]}x{frame.shape[0]}, "
                               f"camera_lock wants {self.width}x{self.height}")
        return frame

    def get_controls(self) -> dict:
        cap, cc = self._open()
        try:
            cc.grab(cap, 0, self.path)
            return cc.read_controls(cap)
        finally:
            cap.release()

    def control_range(self, name: str) -> tuple[float, float] | None:
        """(min, max) the driver reports for a control (`v4l2-ctl --list-ctrls`); None if unknown."""
        import re
        import subprocess

        from pi import calib_capture as cc

        run = self._run or subprocess.run
        try:
            done = run(["v4l2-ctl", "-d", self.path, "--list-ctrls"], capture_output=True, text=True,
                       timeout=5, check=False)
        except (OSError, subprocess.SubprocessError):
            return None
        found = {}
        for line in (done.stdout or "").splitlines():
            match = re.match(r"^\s*(\w+)\s+0x[0-9a-fA-F]+\s+\(\w+\)\s*:\s*min=(-?\d+)\s+max=(-?\d+)", line)
            if match:
                found[match[1]] = (float(match[2]), float(match[3]))
        return next((found[n] for n in cc.V4L2_NAMES.get(name, ()) if n in found), None)

    def set_controls(self, values: dict) -> dict:
        """Remember `values` for every later open and apply them once now.

        Returns {"accepted": [...], "refused": [...]} (the refused names stay in `refused`).
        """
        self._wanted.update({k: v for k, v in values.items() if v is not None})
        cap, _ = self._open()
        cap.release()
        accepted = [k for k in values if values[k] is not None and k not in self.refused]
        return {"accepted": accepted, "refused": list(self.refused)}


class SensorReadError(RuntimeError):
    """A sensor answered badly; the message is the `reason` written to the log row."""


# AHT20 protocol (Aosong AHT20 datasheet), not homefarm values.
AHT20_INIT = [0xBE, 0x08, 0x00]
AHT20_TRIGGER = [0xAC, 0x33, 0x00]
AHT20_INIT_WAIT_S = 0.01
AHT20_MEASURE_WAIT_S = 0.08
AHT20_BUSY = 0x80
AHT20_CALIBRATED = 0x08


def aht20_crc8(data: bytes) -> int:
    """CRC-8, polynomial 0x31, init 0xFF (AHT20 datasheet)."""
    crc = 0xFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def aht20_convert(raw: bytes) -> tuple[float, float]:
    """Temperature (deg C) and relative humidity (%) from the 7 bytes read after a trigger."""
    rh_raw = (raw[1] << 12) | (raw[2] << 4) | (raw[3] >> 4)
    t_raw = ((raw[3] & 0x0F) << 16) | (raw[4] << 8) | raw[5]
    return t_raw / 2**20 * 200 - 50, rh_raw / 2**20 * 100


class Aht20(TempHumSensor):
    """AHT20 temperature/humidity sensor on an I2C bus (bus 1 upper, bus 3 lower; both 0x38).

    Sequence: status byte -> init command if not calibrated -> trigger -> wait -> read 7 bytes.
    Busy bit still set: wait and read once more, then fail with reason `busy`. CRC checked.
    `read()` returns (temp_c, rh_pct) or raises SensorReadError(reason); `measure()` never raises
    for a sensor fault and returns {temp_c, rh_pct, read_ok, reason}.
    """

    def __init__(self, bus: int, address: int | str, sleep: Callable[[float], None] = time.sleep,
                 bus_factory: Callable[[int], object] | None = None) -> None:
        self.bus = int(bus)
        self.address = int(address, 16) if isinstance(address, str) else int(address)
        self._sleep = sleep
        self._bus_factory = bus_factory

    def _open(self):
        if self._bus_factory is not None:
            return self._bus_factory(self.bus)
        from smbus2 import SMBus

        return SMBus(self.bus)

    @staticmethod
    def _read7(bus, address: int) -> bytes:
        if hasattr(bus, "read_bytes"):  # test double
            return bytes(bus.read_bytes(address, 7))
        from smbus2 import i2c_msg

        msg = i2c_msg.read(address, 7)
        bus.i2c_rdwr(msg)
        return bytes(list(msg))

    def read(self) -> tuple[float, float]:
        bus = self._open()
        try:
            status = bus.read_byte(self.address)
            if not status & AHT20_CALIBRATED:
                bus.write_i2c_block_data(self.address, AHT20_INIT[0], AHT20_INIT[1:])
                self._sleep(AHT20_INIT_WAIT_S)
            bus.write_i2c_block_data(self.address, AHT20_TRIGGER[0], AHT20_TRIGGER[1:])
            self._sleep(AHT20_MEASURE_WAIT_S)
            raw = self._read7(bus, self.address)
            if raw[0] & AHT20_BUSY:
                self._sleep(AHT20_MEASURE_WAIT_S)
                raw = self._read7(bus, self.address)
                if raw[0] & AHT20_BUSY:
                    raise SensorReadError("busy")
        except OSError as exc:
            raise SensorReadError(f"i2c_error: {exc}") from exc
        finally:
            close = getattr(bus, "close", None)
            if close:
                close()
        if aht20_crc8(raw[:6]) != raw[6]:
            raise SensorReadError("crc")
        return aht20_convert(raw)

    def measure(self) -> dict:
        try:
            temp_c, rh_pct = self.read()
        except SensorReadError as exc:
            return {"temp_c": None, "rh_pct": None, "read_ok": 0, "reason": str(exc)}
        return {"temp_c": temp_c, "rh_pct": rh_pct, "read_ok": 1, "reason": ""}


class RelayLamp(LampSwitch):
    """LED bars on relay CFR-02 IN1 (`led.relay.in1_gpio`, GPIO17). On/off only, no dimming.

    `active_low` must be measured first (python -m pi.hw_check relay); while it is null the lamp
    refuses to switch and names the key. The relay keeps its state after the process exits only
    if the pin does; check that once on the Pi (docs/wiring.md).
    """

    def __init__(self, relay_config: dict, device_factory: Callable[..., object] | None = None) -> None:
        if relay_config.get("active_low") is None:
            raise ConfigError("config value not set (null), fill: led.relay.active_low "
                              "(measure with python -m pi.hw_check relay)")
        self.pin = int(relay_config["in1_gpio"])
        self.active_low = bool(relay_config["active_low"])
        self._factory = device_factory
        self._device = None
        self._state: bool | None = None

    def _dev(self):
        if self._device is None:
            if self._factory is None:
                from gpiozero import OutputDevice

                self._factory = OutputDevice
            # initial_value=None: leave the relay as it is until set() (cron runs this every minute)
            self._device = self._factory(self.pin, active_high=not self.active_low, initial_value=None)
        return self._device

    def set(self, on: bool) -> None:
        device = self._dev()
        if on:
            device.on()
        else:
            device.off()
        self._state = bool(on)

    def is_on(self) -> bool:
        if self._state is not None:
            return self._state
        return bool(self._dev().value)

    def close(self) -> None:
        if self._device is not None and hasattr(self._device, "close"):
            self._device.close()
        self._device = None
