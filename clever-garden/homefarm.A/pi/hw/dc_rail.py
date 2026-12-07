"""Bridge drive: one 3 V DC motor on an L9110S, open-loop timed moves (D34).

Purpose: `motion.driver = "dc_timed"`. No encoder, no limit switch. Homing drives toward
  `motion.home_end` for `motion.dc.home_drive_s` and calls that x = 0. A move runs for
  |dx| / `dc.speed_mm_s[dir]`; positions are timed estimates (`estimated = True`); the true
  per-shot pose comes from the bed markers (calib/pose_from_markers.py, scan/poses.py).
Input: the `motion` block; L9110S A-IA on `dc.in_a_gpio` (GPIO22), A-IB on `dc.in_b_gpio` (GPIO16).
  `home_end` "a" = the rail end the bridge reaches while A-IA is driven, "b" = while A-IB is.
Output: motor commands; one row per drive in `motion.log_file` (data/logs/motion.csv):
  `timestamp, clock_synced, from_mm, to_mm, direction, duty, duration_s, result, reason`.
Safety: the duty is hard-clamped to `dc.max_duty` (3 V motor on 5 V); every drive has a watchdog
  that stops the motor after duration x `dc.move_timeout_factor`; `stop()` runs in `finally`.
  A drive that overran its timeout leaves the position unknown (home again).
On failure: ConfigError naming null keys; RuntimeError before homing or after a timeout;
  ValueError outside 0..x_travel_mm.
"""

from __future__ import annotations

import csv
import threading
import time
from collections.abc import Callable
from pathlib import Path

from pi.clock import clock_synced, iso_now
from pi.config_loader import ConfigError, require
from pi.hw.base import MotionDriver

ROOT = Path(__file__).resolve().parents[2]
LOG_COLUMNS = ["timestamp", "clock_synced", "from_mm", "to_mm", "direction", "duty", "duration_s",
               "result", "reason"]
HOME_ENDS = ("a", "b")


class RailTimeout(RuntimeError):
    """A drive ran past its timeout; the motor was stopped and the position is unknown."""


class DcRailDriver(MotionDriver):
    estimated = True

    def __init__(self, motion_config: dict, sleep: Callable[[float], None] = time.sleep,
                 motor_factory: Callable[..., object] | None = None,
                 timer_factory: Callable[..., object] = threading.Timer,
                 monotonic: Callable[[], float] = time.monotonic,
                 log_path: Path | None = None,
                 clock: Callable[[], str] = iso_now, synced: Callable[[], int] = clock_synced) -> None:
        super().__init__(motion_config["settle_s"], sleep)
        self.cfg = motion_config
        self.dc = motion_config.get("dc") or {}
        if self.dc.get("max_duty") is None:
            raise ConfigError("config value not set (null), fill: motion.dc.max_duty")
        self.max_duty = float(self.dc["max_duty"])
        if not 0 < self.max_duty <= 1:
            raise ConfigError(f"motion.dc.max_duty must be in (0, 1], got {self.max_duty}")
        self._motor_factory = motor_factory
        self._timer_factory = timer_factory
        self._monotonic = monotonic
        log_file = motion_config.get("log_file") or "data/logs/motion.csv"
        self.log_path = Path(log_path) if log_path else (ROOT / log_file)
        self._clock, self._synced = clock, synced
        self._motor = None
        self._x: float | None = None
        self.last_drive: dict | None = None  # {direction, seconds, duty} of the last finished drive

    # -- config ---------------------------------------------------------------------------

    def _need(self, *keys: str) -> None:
        missing = [k for k in keys if _get(self.cfg, k) is None]
        if missing:
            raise ConfigError("config value not set (null), fill: "
                              + ", ".join(f"motion.{k}" for k in missing))

    def clamp_duty(self, duty: float) -> float:
        """The duty actually used: never above `max_duty`, never below 0."""
        return max(0.0, min(float(duty), self.max_duty))

    def pin_for(self, direction: str) -> str:
        """"a" or "b": which L9110S input drives the bridge in `direction` ("+" or "-")."""
        self._need("home_end")
        home = self.cfg["home_end"]
        if home not in HOME_ENDS:
            raise ConfigError(f"motion.home_end must be 'a' or 'b', got {home!r}")
        other = "b" if home == "a" else "a"
        return home if direction == "-" else other

    # -- hardware -------------------------------------------------------------------------

    def _dev(self):
        if self._motor is None:
            if self._motor_factory is None:
                from gpiozero import Motor

                self._motor_factory = Motor
            self._motor = self._motor_factory(forward=int(self.dc["in_a_gpio"]),
                                              backward=int(self.dc["in_b_gpio"]), pwm=True)
        return self._motor

    def stop(self) -> None:
        if self._motor is not None:
            self._motor.stop()

    def close(self) -> None:
        self.stop()
        if self._motor is not None and hasattr(self._motor, "close"):
            self._motor.close()
        self._motor = None

    def drive(self, pin: str, duty: float, seconds: float, from_mm: float | None = None,
              to_mm: float | None = None, direction: str = "") -> float:
        """Drive input `pin` ("a" or "b") at `duty` (clamped) for `seconds`; always stop.

        Returns the elapsed time. Raises RailTimeout when the drive overran
        seconds x move_timeout_factor (the watchdog stops the motor at that time at the latest).
        """
        self._need("dc.move_timeout_factor")
        used = self.clamp_duty(duty)
        reason = "duty_clamped" if used < float(duty) else ""
        timeout = seconds * float(self.dc["move_timeout_factor"])
        motor = self._dev()
        watchdog = self._timer_factory(timeout, self.stop)
        result = "ok"
        start = self._monotonic()
        try:
            watchdog.start()
            (motor.forward if pin == "a" else motor.backward)(used)
            self._sleep(seconds)
        except BaseException as exc:
            result, reason = "error", f"{type(exc).__name__}: {exc}"
            raise
        finally:
            self.stop()
            watchdog.cancel()
            elapsed = self._monotonic() - start
            if result == "ok" and elapsed > timeout:
                result, reason = "timeout", f"ran {elapsed:.3f} s, timeout {timeout:.3f} s"
            self._log(from_mm, to_mm, direction or pin, used, elapsed, result, reason)
        if result == "timeout":
            self._x = None
            raise RailTimeout(f"rail drive {reason}; motor stopped, position unknown, home again")
        self.last_drive = {"direction": direction or pin, "seconds": round(elapsed, 4), "duty": round(used, 4)}
        return elapsed

    # -- MotionDriver ---------------------------------------------------------------------

    def _home(self) -> None:
        self._need("home_end", "dc.home_drive_s", "dc.duty")
        self._x = None
        self.drive(self.pin_for("-"), self.dc["duty"], float(self.dc["home_drive_s"]),
                   from_mm=None, to_mm=0.0, direction="home")
        self._x = 0.0

    def run_time(self, from_mm: float, to_mm: float) -> tuple[str, float]:
        """(direction, seconds) of a timed move."""
        direction = "+" if to_mm > from_mm else "-"
        speed = _get(self.cfg, f"dc.speed_mm_s.{direction}")
        if speed is None:
            raise ConfigError(f"config value not set (null), fill: motion.dc.speed_mm_s.{direction}")
        if speed <= 0:
            raise ConfigError(f"motion.dc.speed_mm_s.{direction} must be positive, got {speed}")
        return direction, abs(to_mm - from_mm) / float(speed)

    def _move(self, x_mm: float) -> None:
        if self._x is None:
            raise RuntimeError("bridge not homed (or position lost after a timeout)")
        require({"motion": self.cfg}, ["motion.x_travel_mm"])
        travel = float(self.cfg["x_travel_mm"])
        if not 0 <= x_mm <= travel:
            raise ValueError(f"x = {x_mm} mm is outside the travel range 0..{travel} mm")
        if x_mm == self._x:
            return
        self._need("dc.duty")
        direction, seconds = self.run_time(self._x, x_mm)
        start_x = self._x
        self._x = None  # unknown while moving / if the drive fails
        self.drive(self.pin_for(direction), self.dc["duty"], seconds, from_mm=start_x, to_mm=x_mm,
                   direction=direction)
        self._x = float(x_mm)

    def position(self) -> float:
        if self._x is None:
            raise RuntimeError("bridge not homed")
        return self._x

    # -- log ------------------------------------------------------------------------------

    def _log(self, from_mm, to_mm, direction, duty, duration_s, result, reason) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        is_new = not self.log_path.exists() or self.log_path.stat().st_size == 0
        with self.log_path.open("a", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            if is_new:
                writer.writerow(LOG_COLUMNS)
            writer.writerow([self._clock(), self._synced(), "" if from_mm is None else from_mm,
                             "" if to_mm is None else to_mm, direction, round(duty, 4),
                             round(duration_s, 4), result, reason])


def _get(node: object, dotted: str) -> object:
    for part in dotted.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node
