"""Hardware interfaces.

`runtime.mode` in config picks the implementation:
"pi" uses pi/hw/real.py, "pc_sim" uses pi/hw/fake.py.
The motion driver is picked by `motion.driver` (pi/hw/motion.py), the tilt driver by
`led_tilt.driver` (pi/hw/led_tilt.py), the lamp by `led.control` (`make_lamp`, pi/hw/motion.py).
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np


class Camera(ABC):
    @abstractmethod
    def capture(self) -> np.ndarray:
        """Return one BGR frame."""

    def get_controls(self) -> dict:
        """Current `auto_exposure`, `exposure`, `auto_white_balance`, `white_balance`."""
        raise NotImplementedError("this camera cannot report its controls")

    def set_controls(self, values: dict) -> None:
        """Set the controls named in `values` (same keys as `get_controls`)."""
        raise NotImplementedError("this camera cannot set its controls")


class TempHumSensor(ABC):
    @abstractmethod
    def read(self) -> tuple[float, float]:
        """Return (temp_c, rh_pct)."""


class LampSwitch(ABC):
    @abstractmethod
    def set(self, on: bool) -> None:
        """Switch the lamp on or off."""

    @abstractmethod
    def is_on(self) -> bool:
        """Return the last state set."""


class MotionDriver(ABC):
    """Bridge on one rail axis, x only (D18). Positions are motor-frame mm after homing.

    `home` and `move_to` return only after the carriage has stood still for `settle_s`,
    so a capture may follow directly. `estimated` is True when `position()` is an open-loop
    estimate (timed DC drive, D34): the true per-shot pose then comes from the bed markers.
    """

    estimated = False

    def __init__(self, settle_s: float, sleep: Callable[[float], None] = time.sleep) -> None:
        self.settle_s = settle_s
        self._sleep = sleep

    def home(self) -> None:
        self._home()
        self._sleep(self.settle_s)

    def move_to(self, x_mm: float) -> None:
        self._move(x_mm)
        self._sleep(self.settle_s)

    @abstractmethod
    def _home(self) -> None:
        """Drive to the home end and set the position to 0 (no limit switch on this build, D34)."""

    @abstractmethod
    def _move(self, x_mm: float) -> None:
        """Move to the commanded position; raise ValueError outside the travel range."""

    @abstractmethod
    def position(self) -> float:
        """Return the commanded (or estimated) x_mm; RuntimeError before homing."""

    @abstractmethod
    def stop(self) -> None:
        """Stop any motion now."""
