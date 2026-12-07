"""LED bar tilt servos (led1 and led3; led2 is fixed).

Purpose: one interface for the tilt actuators of the LED bars: MG90S servos on the Pi's kernel
  hardware PWM (D35): led1 on GPIO18 (PWM0), led3 on GPIO19 (PWM1).
Input: the full config (`led_tilt` block); `make_tilt_driver` picks the implementation.
Output: a LedTiltDriver. Angles are degrees, as commanded by `set_angle` or `home`. A servo has
  no feedback: `angle()` is the last command, not a measurement.
On failure: ConfigError naming null keys (pulse mapping, limits, move time, home angle);
  RuntimeError when no PWM chip with two channels exists (the error names the overlay line).
Safety checks (park, bridge moves) live in pi/hw/interlock.py; this driver only clamps to
  [angle_min_deg, angle_max_deg].
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path

from pi.config_loader import ConfigError, require

PWM_OVERLAY_LINE = "dtoverlay=pwm-2chan,pin=18,func=2,pin2=19,func2=2"
SYSFS_PWM = Path("/sys/class/pwm")
EXPORT_WAIT_S, EXPORT_POLL_S = 2.0, 0.05  # udev needs a moment to create pwmN after export


class LedTiltDriver(ABC):
    @abstractmethod
    def home(self) -> None:
        """Move every bar to its home angle."""

    @abstractmethod
    def set_angle(self, bar: str, deg: float) -> None:
        """Move `bar` to `deg` degrees."""

    @abstractmethod
    def angle(self, bar: str) -> float:
        """Return the last angle commanded for `bar`."""


class SimLedTiltDriver(LedTiltDriver):
    """In-memory tilt driver. Starts at `home_deg`; `history` holds (bar, deg) per command."""

    def __init__(self, bars: list[str], home_deg: float) -> None:
        self.bars = list(bars)
        self.home_deg = float(home_deg)
        self._angles = {bar: self.home_deg for bar in self.bars}
        self.history: list[tuple[str, float]] = []

    def _check_bar(self, bar: str) -> None:
        if bar not in self._angles:
            raise ValueError(f"unknown LED bar: {bar}")

    def home(self) -> None:
        for bar in self.bars:
            self._angles[bar] = self.home_deg
            self.history.append((bar, self.home_deg))

    def set_angle(self, bar: str, deg: float) -> None:
        self._check_bar(bar)
        self._angles[bar] = float(deg)
        self.history.append((bar, float(deg)))

    def angle(self, bar: str) -> float:
        self._check_bar(bar)
        return self._angles[bar]


class ServoTiltDriver(LedTiltDriver):
    """MG90S servos through `/sys/class/pwm/pwmchipN/pwmM` (no software PWM: it jitters).

    period = 1e9 / `servo.freq_hz` ns (50 Hz: RC-servo convention); duty_cycle = pulse in ns.
    Pulse is linear in the angle: `pulse_us_at_min_deg` at `angle_min_deg`, `pulse_us_at_max_deg`
    at `angle_max_deg` (a number for both bars, or {"led1": .., "led3": ..} when the servos are
    mounted mirrored). Commands are clamped to the limits. After each command it waits
    `servo.move_time_s` so the bar has arrived before anything else happens. With `hold_signal`
    the pulse stays on; `release()` disables the channel (the servo goes limp).
    The last command survives the process in sysfs: `angle()` reads it back from duty_cycle when
    this process has not commanded the bar yet.
    """

    def __init__(self, led_tilt_config: dict, sysfs_root: Path = SYSFS_PWM,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.cfg = led_tilt_config
        self.servo = led_tilt_config.get("servo") or {}
        self.bars = list(led_tilt_config.get("bars") or [])
        self.root = Path(sysfs_root)
        self._sleep = sleep
        self._angles: dict[str, float] = {}
        self._chip: Path | None = None

    # -- config -------------------------------------------------------------------------

    def _need(self, keys: list[str]) -> None:
        require({"led_tilt": self.cfg}, [f"led_tilt.{k}" for k in keys])

    def _pulse_ends(self, bar: str) -> tuple[float, float]:
        ends = []
        for key in ("pulse_us_at_min_deg", "pulse_us_at_max_deg"):
            value = self.servo.get(key)
            if isinstance(value, dict):
                value = value.get(bar)
                key = f"{key}.{bar}"
            if value is None:
                raise ConfigError(f"config value not set (null), fill: led_tilt.servo.{key} "
                                  "(find it with python -m pi.hw_check servo)")
            ends.append(float(value))
        return ends[0], ends[1]

    def limits(self) -> tuple[float, float]:
        self._need(["angle_min_deg", "angle_max_deg"])
        lo, hi = float(self.cfg["angle_min_deg"]), float(self.cfg["angle_max_deg"])
        if lo >= hi:
            raise ConfigError(f"led_tilt.angle_min_deg ({lo}) must be below led_tilt.angle_max_deg ({hi})")
        return lo, hi

    def pulse_us(self, bar: str, deg: float) -> float:
        """Pulse width for `deg`, clamped to the angle limits."""
        self._check_bar(bar)
        lo, hi = self.limits()
        p_lo, p_hi = self._pulse_ends(bar)
        deg = min(max(float(deg), lo), hi)
        return p_lo + (deg - lo) / (hi - lo) * (p_hi - p_lo)

    def angle_of_pulse(self, bar: str, pulse_us: float) -> float:
        lo, hi = self.limits()
        p_lo, p_hi = self._pulse_ends(bar)
        return lo + (pulse_us - p_lo) / (p_hi - p_lo) * (hi - lo)

    def period_ns(self) -> int:
        self._need(["servo.freq_hz"])
        return round(1e9 / float(self.servo["freq_hz"]))

    def _check_bar(self, bar: str) -> None:
        if bar not in self.bars:
            raise ValueError(f"unknown LED bar: {bar} (led_tilt.bars = {self.bars})")

    # -- sysfs --------------------------------------------------------------------------

    def chip(self) -> Path:
        """The configured pwmchip, or the first one with at least 2 channels."""
        if self._chip is not None:
            return self._chip
        configured = self.servo.get("pwm_chip")
        if configured is not None:
            chip = self.root / f"pwmchip{int(configured)}"
            if not chip.is_dir():
                raise RuntimeError(f"{chip} not found (led_tilt.servo.pwm_chip = {configured}); "
                                   f"is '{PWM_OVERLAY_LINE}' in /boot/firmware/config.txt?")
            self._chip = chip
            return chip
        for chip in sorted(self.root.glob("pwmchip*")):
            try:
                if int((chip / "npwm").read_text().strip()) >= 2:
                    self._chip = chip
                    return chip
            except (OSError, ValueError):
                continue
        raise RuntimeError(f"no PWM chip with 2 channels under {self.root}: add "
                           f"'{PWM_OVERLAY_LINE}' and 'dtparam=audio=off' to "
                           "/boot/firmware/config.txt and reboot (docs/pi_setup_hw.md)")

    def channel_dir(self, bar: str) -> Path:
        self._check_bar(bar)
        self._need([f"servo.pwm_channel.{bar}"])
        channel = int(self.servo["pwm_channel"][bar])
        path = self.chip() / f"pwm{channel}"
        if not path.is_dir():
            (self.chip() / "export").write_text(str(channel))
            waited = 0.0
            while not (path / "duty_cycle").exists():
                if waited >= EXPORT_WAIT_S:
                    raise RuntimeError(f"{path} did not appear after export")
                self._sleep(EXPORT_POLL_S)
                waited += EXPORT_POLL_S
        return path

    @staticmethod
    def _write(path: Path, value: int | str) -> None:
        path.write_text(str(value))

    def write_pulse(self, bar: str, pulse_us: float) -> int:
        """Set one bar's pulse (raw, no mapping) and enable the channel. Returns duty_cycle ns."""
        path = self.channel_dir(bar)
        period = self.period_ns()
        duty = round(pulse_us * 1000)
        if not 0 < duty < period:
            raise ValueError(f"pulse {pulse_us} us does not fit the {period} ns period")
        try:
            current = int((path / "period").read_text().strip() or 0)
        except (OSError, ValueError):
            current = 0
        if current != period:
            self._write(path / "duty_cycle", 0)  # duty must stay <= period while it changes
            self._write(path / "period", period)
        self._write(path / "duty_cycle", duty)
        self._write(path / "enable", 1)
        return duty

    def release(self, bar: str | None = None) -> None:
        """Disable the PWM channel of `bar` (all bars when None): the servo stops holding."""
        for name in [bar] if bar else self.bars:
            self._write(self.channel_dir(name) / "enable", 0)
            self._angles.pop(name, None)

    # -- LedTiltDriver ------------------------------------------------------------------

    def set_angle(self, bar: str, deg: float) -> None:
        self._need(["servo.move_time_s"])
        lo, hi = self.limits()
        target = min(max(float(deg), lo), hi)
        self.write_pulse(bar, self.pulse_us(bar, target))
        self._angles[bar] = target
        self._sleep(float(self.servo["move_time_s"]))
        if not self.servo.get("hold_signal", True):
            self._write(self.channel_dir(bar) / "enable", 0)

    def home(self) -> None:
        self._need(["home_deg"])
        for bar in self.bars:
            self.set_angle(bar, float(self.cfg["home_deg"]))

    def angle(self, bar: str) -> float:
        """Last commanded angle (not measured: a servo has no feedback)."""
        self._check_bar(bar)
        if bar in self._angles:
            return self._angles[bar]
        path = self.channel_dir(bar)
        try:
            enabled = (path / "enable").read_text().strip() == "1"
            duty = int((path / "duty_cycle").read_text().strip() or 0)
        except (OSError, ValueError):
            enabled, duty = False, 0
        if not enabled or duty <= 0:
            raise RuntimeError(f"{bar}: no angle commanded since boot (PWM off); run home first")
        return self.angle_of_pulse(bar, duty / 1000)


def make_tilt_driver(config: dict) -> LedTiltDriver:
    """Build the driver named by `led_tilt.driver`: "sim" or "servo_hwpwm"."""
    require(config, ["led_tilt.driver"])
    tilt_cfg = config["led_tilt"]
    kind = tilt_cfg["driver"]
    if kind == "sim":
        require(config, ["led_tilt.home_deg"])
        return SimLedTiltDriver(tilt_cfg["bars"], tilt_cfg["home_deg"])
    if kind == "servo_hwpwm":
        return ServoTiltDriver(tilt_cfg)
    raise ConfigError(f"led_tilt.driver {kind!r} has no driver; use 'sim' or 'servo_hwpwm'")
