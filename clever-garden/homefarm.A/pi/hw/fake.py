"""Fake hardware for PC simulation (`runtime.mode = "pc_sim"`). No device access."""

import time
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

from pi.hw.base import Camera, LampSwitch, MotionDriver, TempHumSensor


class FakeCamera(Camera):
    """Returns the same image file on every capture."""

    def __init__(self, image_path: Path) -> None:
        self.image_path = Path(image_path)

    def capture(self) -> np.ndarray:
        # imdecode, not cv2.imread: imread fails on non-ASCII Windows paths
        data = np.frombuffer(self.image_path.read_bytes(), dtype=np.uint8)
        image = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"not a readable image: {self.image_path}")
        return image


class FakeSensor(TempHumSensor):
    """Returns the fixed values it was given."""

    def __init__(self, temp_c: float, rh_pct: float) -> None:
        self.temp_c = temp_c
        self.rh_pct = rh_pct

    def read(self) -> tuple[float, float]:
        return self.temp_c, self.rh_pct


class FakeLampSwitch(LampSwitch):
    """Records every state it is set to; starts off."""

    def __init__(self) -> None:
        self.history: list[bool] = []

    def set(self, on: bool) -> None:
        self.history.append(on)

    def is_on(self) -> bool:
        return bool(self.history) and self.history[-1]


class SimDriver(MotionDriver):
    """Bridge on one rail axis without hardware. Optional injected errors, to test the rail fit.

    All injected errors are made-up test inputs, not measured values. With `u = x / x_travel`:
    `sag_mm`       drop at full travel, growing with u**2 (first guess for a drawer slide);
    `drift_y_mm`   sideways (y) offset at full travel, growing with u;
    `yaw_deg`, `roll_deg`, `pitch_deg`  bridge rotation at full travel (about bed z, x, y), growing with u;
    `backlash_mm`  the bridge stops `backlash_mm / 2` short of the target in the direction it moved;
    `play_mm`      after each move the bridge sits up to this far off in x (seeded, repeatable).
    """

    def __init__(self, x_travel_mm: float, settle_s: float,
                 sleep: Callable[[float], None] = time.sleep, sag_mm: float = 0.0,
                 drift_y_mm: float = 0.0, yaw_deg: float = 0.0, roll_deg: float = 0.0,
                 pitch_deg: float = 0.0, backlash_mm: float = 0.0, play_mm: float = 0.0,
                 seed: int = 0) -> None:
        super().__init__(settle_s, sleep)
        self.travel = float(x_travel_mm)
        self.sag_mm, self.drift_y_mm, self.backlash_mm, self.play_mm = sag_mm, drift_y_mm, backlash_mm, play_mm
        self.rotation_deg = np.array([roll_deg, pitch_deg, yaw_deg], float)
        self._rng = np.random.default_rng(seed)
        self._position: float | None = None
        self._direction = 0.0  # +1 last move toward +x, -1 toward -x
        self._play = 0.0
        self.stopped = False
        self.moves: list[float] = []

    def _home(self) -> None:
        self._position = 0.0
        self._direction = 0.0
        self._play = 0.0
        self.stopped = False

    def _move(self, x_mm: float) -> None:
        if self._position is None:
            raise RuntimeError("bridge not homed")
        if not 0 <= x_mm <= self.travel:
            raise ValueError(f"x = {x_mm} mm is outside the travel range 0..{self.travel} mm")
        if x_mm != self._position:
            self._direction = 1.0 if x_mm > self._position else -1.0
        self._position = float(x_mm)
        self._play = float(self._rng.uniform(-self.play_mm, self.play_mm)) if self.play_mm else 0.0
        self.moves.append(float(x_mm))

    def position(self) -> float:
        if self._position is None:
            raise RuntimeError("bridge not homed")
        return self._position

    def stop(self) -> None:
        self.stopped = True

    def _u(self, x_mm: float) -> float:
        return x_mm / self.travel

    def sag_at(self, x_mm: float) -> float:
        """Injected drop (mm, positive = lower) at a commanded position."""
        return self.sag_mm * self._u(x_mm) ** 2

    def drift_at(self, x_mm: float) -> float:
        return self.drift_y_mm * self._u(x_mm)

    def rotation_at(self, x_mm: float) -> np.ndarray:
        """Injected (roll, pitch, yaw) in degrees at a commanded position."""
        return self.rotation_deg * self._u(x_mm)

    def true_offset(self) -> np.ndarray:
        """Where the bridge really is, minus the commanded position: (dx, dy, dz) mm, motor axes."""
        x_mm = self.position()
        dx = -self._direction * self.backlash_mm / 2 + self._play
        return np.array([dx, self.drift_at(x_mm), -self.sag_at(x_mm)])

    def true_rotation(self) -> np.ndarray:
        """Bridge rotation now, as a 3x3 matrix in the bed frame (applied about the rig centre)."""
        roll, pitch, yaw = np.radians(self.rotation_at(self.position()))
        return cv2.Rodrigues(np.array([roll, pitch, yaw]))[0]
