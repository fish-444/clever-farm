"""Safety interlock between the bridge (rail axis x) and the LED tilt motors.

Purpose: the only path for tilting LED bars and moving the bridge while tilt motors exist.
  A bar may tilt only inside [angle_min_deg, angle_max_deg] and, when `tilt_requires_park`,
  only while the bridge stands at `motion.park_x_mm`. The bridge may move only while every
  bar is at `home_deg` (or at `safe_while_moving_deg`, when that is set).
Input: a motion object (`move_to(x_mm)`, `position() -> x_mm`, `home()`), a LedTiltDriver
  or None, the full config, the tilt log CSV path.
Output: commands passed to the drivers; one CSV row per bar move in the tilt log
  (`time, bar, from_deg, to_deg, bridge_x_mm`).
On failure: ConfigError naming null keys (refuses to run at all while a limit is null);
  InterlockError for a refused command, before anything moves.
"""

from __future__ import annotations

import csv
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from pi.config_loader import ConfigError, lookup, require
from pi.hw.led_tilt import LedTiltDriver

TILT_LOG_COLUMNS = ["time", "bar", "from_deg", "to_deg", "bridge_x_mm"]
ANGLE_TOLERANCE_DEG = 1e-6


class InterlockError(RuntimeError):
    """A tilt or bridge command was refused by the interlock; nothing was moved."""


def iso_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class Interlock:
    def __init__(
        self,
        motion: object,
        tilt: LedTiltDriver | None,
        config: dict,
        log_path: Path,
        clock: Callable[[], str] = iso_now,
    ) -> None:
        self.motion = motion
        self.tilt_driver = tilt
        self.config = config
        self.log_path = Path(log_path)
        self.clock = clock
        if tilt is None:
            return
        require(
            config,
            ["led_tilt.angle_min_deg", "led_tilt.angle_max_deg", "led_tilt.home_deg"],
        )
        cfg = config["led_tilt"]
        self.min_deg = float(cfg["angle_min_deg"])
        self.max_deg = float(cfg["angle_max_deg"])
        self.home_deg = float(cfg["home_deg"])
        if self.min_deg >= self.max_deg:
            raise ConfigError(
                f"led_tilt.angle_min_deg ({self.min_deg}) must be below "
                f"led_tilt.angle_max_deg ({self.max_deg})"
            )
        if not self.min_deg <= self.home_deg <= self.max_deg:
            raise ConfigError(
                f"led_tilt.home_deg ({self.home_deg}) outside "
                f"[{self.min_deg}, {self.max_deg}]"
            )
        self.bars = list(cfg.get("bars") or [])
        safe = cfg.get("safe_while_moving_deg")
        self.safe_deg = None if safe is None else float(safe)

    # -- tilt -------------------------------------------------------------------------

    def _require_tilt(self) -> LedTiltDriver:
        if self.tilt_driver is None:
            raise InterlockError("no LED tilt motors present (tilt driver is None)")
        return self.tilt_driver

    def _bridge_x(self) -> float:
        try:
            return float(self.motion.position())
        except RuntimeError as exc:
            raise InterlockError(f"bridge position unknown: {exc}") from exc

    def _check_parked(self) -> float:
        """Return the bridge x; raise InterlockError unless parked (when parking is required)."""
        if not lookup(self.config, "led_tilt.tilt_requires_park"):
            return self._bridge_x()
        require(self.config, ["motion.park_x_mm", "led_tilt.park_tolerance_mm"])
        park_x = float(self.config["motion"]["park_x_mm"])
        tol = float(self.config["led_tilt"]["park_tolerance_mm"])
        x = self._bridge_x()
        if abs(x - park_x) > tol:
            raise InterlockError(
                f"tilt refused: bridge at x={x} mm, not within {tol} mm of park x={park_x} mm"
            )
        return x

    def tilt(self, bar: str, deg: float) -> None:
        """Move one bar to `deg`, if the interlock allows it, and log the move."""
        driver = self._require_tilt()
        if bar not in self.bars:
            raise InterlockError(
                f"tilt refused: {bar!r} is not in led_tilt.bars {self.bars}"
            )
        if not self.min_deg <= deg <= self.max_deg:
            raise InterlockError(
                f"tilt refused: {deg} deg outside [{self.min_deg}, {self.max_deg}] for {bar}"
            )
        x = self._check_parked()
        from_deg = driver.angle(bar)
        driver.set_angle(bar, deg)
        self._log(bar, from_deg, deg, x)

    def home_tilt(self) -> None:
        """Move every bar to home and log one row per bar."""
        driver = self._require_tilt()
        before = {bar: driver.angle(bar) for bar in self.bars}
        driver.home()
        x = self._bridge_x_or_none()
        for bar in self.bars:
            self._log(bar, before[bar], driver.angle(bar), x)

    def _bridge_x_or_none(self) -> float | None:
        try:
            return float(self.motion.position())
        except RuntimeError:
            return None

    def _log(self, bar: str, from_deg: float, to_deg: float, x: float | None) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        is_new = not self.log_path.exists() or self.log_path.stat().st_size == 0
        with self.log_path.open("a", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            if is_new:
                writer.writerow(TILT_LOG_COLUMNS)
            writer.writerow(
                [self.clock(), bar, from_deg, to_deg, "" if x is None else x]
            )

    # -- bridge -----------------------------------------------------------------------

    def bars_at_rest(self) -> bool:
        """True when no tilt motors exist or every bar is at home (or at the safe angle)."""
        if self.tilt_driver is None:
            return True
        for bar in self.bars:
            deg = self.tilt_driver.angle(bar)
            at_home = abs(deg - self.home_deg) <= ANGLE_TOLERANCE_DEG
            at_safe = (
                self.safe_deg is not None
                and abs(deg - self.safe_deg) <= ANGLE_TOLERANCE_DEG
            )
            if not (at_home or at_safe):
                return False
        return True

    def _check_bars_for_move(self) -> None:
        if not self.bars_at_rest():
            angles = {bar: self.tilt_driver.angle(bar) for bar in self.bars}
            raise InterlockError(
                f"bridge move refused: LED bars not at home ({self.home_deg} deg): {angles}"
            )

    def move_bridge(self, x_mm: float) -> None:
        """Move the bridge to `x_mm` once every bar is at rest."""
        self._check_bars_for_move()
        self.motion.move_to(x_mm)

    def park(self) -> None:
        """Move the bridge to `motion.park_x_mm` once every bar is at rest."""
        require(self.config, ["motion.park_x_mm"])
        self._check_bars_for_move()
        self.motion.move_to(float(self.config["motion"]["park_x_mm"]))
