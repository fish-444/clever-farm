"""Water level from a downward HC-SR04+ ultrasonic sensor (D36).

Purpose: the sensor is fixed at cultivation-surface height and looks down at the solution.
  Read the distance from the sensor face to the water surface, take the median of several
  readings and turn it into a level (`mount_height_mm - distance`).
Input: a WaterLevelSensor and the full config (`water_level` block). The ultrasonic sensor needs
  the air temperature (deg C) from `water_level.ultrasonic.temp_source` (aht_lower) for the
  speed of sound c = 331.3 + 0.606 T m/s; the temperature used is recorded with each reading.
Output: a reading dict (`measure`); rows appended to data/logs/water_level.csv (`log_reading`),
  with the same `timestamp` and `clock_synced` columns as data/logs/sensor.csv.
On failure: ConfigError naming null keys; a failed ping (echo timeout, no temperature) is a
  ReadingError with a reason: `measure` keeps it as an invalid sample (never dropped), takes the
  median over the good samples and marks the whole reading invalid with that reason.
"""

from __future__ import annotations

import csv
import statistics
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path

import numpy as np

from pi.config_loader import ConfigError, require

LOG_COLUMNS = [
    "timestamp",
    "clock_synced",
    "distance_mm",
    "level_mm",
    "spread_mm",
    "samples",
    "valid",
    "reason",
    "temp_c_used",
]
# HC-SR04 datasheet / physics, not homefarm values.
TRIGGER_US = 10
MIN_CYCLE_S = 0.06  # datasheet: at least 60 ms between pings (echo of the last one dies away)
GPIOCHIP = 0  # main header GPIO chip on the Pi 4 (lgpio numbering)


def speed_of_sound_m_s(temp_c: float) -> float:
    return 331.3 + 0.606 * float(temp_c)


def echo_to_mm(echo_us: float, temp_c: float) -> float:
    """Distance (mm) from the echo pulse length (µs): out and back at the speed of sound."""
    return echo_us * 1e-6 * speed_of_sound_m_s(temp_c) / 2 * 1000


class ReadingError(RuntimeError):
    """One raw reading failed; the message is the reason (e.g. `echo_timeout`)."""


class WaterLevelSensor(ABC):
    temp_c_used: float | None = None

    @abstractmethod
    def read_distance_mm(self) -> float:
        """Return one raw reading in mm, or raise ReadingError(reason)."""


class SimWaterLevelSensor(WaterLevelSensor):
    """Simulated sensor: `mount_height_mm - level_mm` plus seeded gaussian noise,
    or the values of `readings` in order (to inject outliers or short-range readings;
    a None value stands for a failed ping with reason `echo_timeout`)."""

    def __init__(
        self,
        level_mm: float,
        mount_height_mm: float,
        noise_mm: float = 0.0,
        seed: int = 0,
        readings: list[float | None] | None = None,
    ) -> None:
        self.level_mm = level_mm
        self.mount_height_mm = mount_height_mm
        self.noise_mm = noise_mm
        self._rng = np.random.default_rng(seed)
        self._readings = None if readings is None else list(readings)

    def read_distance_mm(self) -> float:
        if self._readings is not None:
            if not self._readings:
                raise RuntimeError("simulated readings exhausted")
            value = self._readings.pop(0)
            if value is None:
                raise ReadingError("echo_timeout")
            return float(value)
        noise = self._rng.normal(0.0, self.noise_mm) if self.noise_mm else 0.0
        return float(self.mount_height_mm - self.level_mm + noise)


class UltrasonicSensor(WaterLevelSensor):
    """HC-SR04+ on `ultrasonic.trig_gpio` (GPIO5) / `echo_gpio` (GPIO6), 3.3 V supply.

    lgpio alert callbacks timestamp both echo edges (kernel ticks, ns -> µs); the caller waits on
    an Event, no busy-wait. 10 µs trigger pulse; no falling edge within `echo_timeout_ms` ->
    ReadingError("echo_timeout"). No temperature -> ReadingError("no_temp").
    """

    def __init__(self, water_level_config: dict, temp_c: float | None = None,
                 lgpio_module=None, sleep: Callable[[float], None] = time.sleep) -> None:
        self.cfg = water_level_config
        self.us = water_level_config.get("ultrasonic") or {}
        self.temp_c_used = None if temp_c is None else float(temp_c)
        self._lgpio = lgpio_module
        self._sleep = sleep
        self._handle = None
        self._last_ping: float | None = None

    def _need(self, keys: list[str]) -> None:
        require({"water_level": self.cfg}, [f"water_level.{k}" for k in keys])

    def _lg(self):
        if self._lgpio is None:
            import lgpio

            self._lgpio = lgpio
        return self._lgpio

    def _open(self):
        if self._handle is None:
            lg = self._lg()
            self._handle = lg.gpiochip_open(GPIOCHIP)
            lg.gpio_claim_output(self._handle, int(self.us["trig_gpio"]), 0)
            lg.gpio_claim_alert(self._handle, int(self.us["echo_gpio"]), lg.BOTH_EDGES)
        return self._handle

    def close(self) -> None:
        if self._handle is not None:
            self._lg().gpiochip_close(self._handle)
            self._handle = None

    def ping_us(self) -> float | None:
        """Echo pulse length in µs, or None on timeout."""
        self._need(["ultrasonic.trig_gpio", "ultrasonic.echo_gpio", "ultrasonic.echo_timeout_ms"])
        lg = self._lg()
        handle = self._open()
        if self._last_ping is not None:
            wait = MIN_CYCLE_S - (time.monotonic() - self._last_ping)
            if wait > 0:
                self._sleep(wait)
        edges: dict[str, int] = {}
        done = threading.Event()

        def on_edge(chip, gpio, level, tick_ns):
            if level == 1 and "rise" not in edges:
                edges["rise"] = tick_ns
            elif level == 0 and "rise" in edges:
                edges["fall"] = tick_ns
                done.set()

        callback = lg.callback(handle, int(self.us["echo_gpio"]), lg.BOTH_EDGES, on_edge)
        try:
            lg.gpio_trigger(handle, int(self.us["trig_gpio"]), TRIGGER_US, 1)
            done.wait(float(self.us["echo_timeout_ms"]) / 1000)
        finally:
            callback.cancel()
            self._last_ping = time.monotonic()
        if "fall" not in edges:
            return None
        return (edges["fall"] - edges["rise"]) / 1000

    def read_distance_mm(self) -> float:
        if self.temp_c_used is None:
            raise ReadingError("no_temp")
        echo = self.ping_us()
        if echo is None:
            raise ReadingError("echo_timeout")
        return echo_to_mm(echo, self.temp_c_used)


def make_sensor(config: dict, temp_c: float | None = None) -> WaterLevelSensor:
    """Build the sensor named by `water_level.sensor_type` ("ultrasonic")."""
    require(config, ["water_level.sensor_type"])
    cfg = config["water_level"]
    kind = cfg["sensor_type"]
    if kind == "ultrasonic":
        return UltrasonicSensor(cfg, temp_c=temp_c)
    raise ConfigError(
        f"water_level.sensor_type {kind!r} not allowed; use 'ultrasonic' "
        "(tests build SimWaterLevelSensor directly)"
    )


def measure(sensor: WaterLevelSensor, config: dict) -> dict:
    """Take `water_level.samples` readings and return the median-based level reading."""
    require(
        config,
        [
            "water_level.mount_height_mm",
            "water_level.min_range_mm",
            "water_level.samples",
            "water_level.max_spread_mm",
        ],
    )
    cfg = config["water_level"]
    count = int(cfg["samples"])
    if count < 1:
        raise ConfigError(f"water_level.samples must be at least 1, got {count}")
    readings: list[float | None] = []
    failures: list[str] = []
    for _ in range(count):
        try:
            readings.append(float(sensor.read_distance_mm()))
        except ReadingError as exc:
            readings.append(None)
            if str(exc) not in failures:
                failures.append(str(exc))
    good = [r for r in readings if r is not None]
    reasons = list(failures)
    if good:
        distance = float(statistics.median(good))
        spread = max(good) - min(good)
        if spread > float(cfg["max_spread_mm"]):
            reasons.append("spread")
        if any(r < float(cfg["min_range_mm"]) for r in good):
            reasons.append("below_min_range")
        level = float(cfg["mount_height_mm"]) - distance
    else:
        distance = spread = level = None
    return {
        "distance_mm": distance,
        "level_mm": level,
        "spread_mm": spread,
        "samples": count,
        "valid": not reasons,
        "reason": ";".join(reasons),
        "readings": readings,
        "temp_c_used": sensor.temp_c_used,
    }


def log_reading(path: Path, reading: dict, clock_synced: str, timestamp: str) -> None:
    """Append one reading as a CSV row (header first when the file is new)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists() or path.stat().st_size == 0
    blank = lambda v: "" if v is None else v
    with path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        if is_new:
            writer.writerow(LOG_COLUMNS)
        writer.writerow(
            [
                timestamp,
                clock_synced,
                blank(reading["distance_mm"]),
                blank(reading["level_mm"]),
                blank(reading["spread_mm"]),
                reading["samples"],
                int(bool(reading["valid"])),
                reading["reason"],
                blank(reading.get("temp_c_used")),
            ]
        )
