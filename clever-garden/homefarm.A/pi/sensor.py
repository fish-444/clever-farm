"""Read the temperature/humidity sensors and the water level.

Purpose: AHT20 upper (bus 1, on the bridge) and lower (bus 3, fixed breadboard), then the
HC-SR04+ water level with the `aht_lower` air temperature for the speed of sound (D36).
Input: config. Hardware only with `runtime.mode = "pi"`; on "pc_sim" every row is read_ok 0.
Output: rows appended to data/logs/sensor.csv
  (`timestamp, clock_synced, sensor_id, temp_c, rh_pct, read_ok, reason`) and one row to
  `water_level.log_file` (pi/hw/water_level.py). Every row carries `clock_synced` (no RTC, D33).
On failure: `read_ok=0` row with a reason, keep going (also for a null water-level config key).
"""

from __future__ import annotations

import csv
from collections.abc import Callable
from pathlib import Path

from pi.clock import clock_synced, iso_now
from pi.config_loader import ConfigError
from pi.hw.water_level import WaterLevelSensor, log_reading, make_sensor, measure

ROOT = Path(__file__).resolve().parent.parent
SENSOR_COLUMNS = ["timestamp", "clock_synced", "sensor_id", "temp_c", "rh_pct", "read_ok", "reason"]
AHT_IDS = ["aht_upper", "aht_lower"]
NO_HARDWARE = "pc_sim: no sensor hardware"


def default_aht(config: dict, sensor_id: str):
    if config["runtime"]["mode"] != "pi":
        return None
    from pi.hw.real import Aht20

    cfg = config["sensors"][sensor_id]
    return Aht20(cfg["bus"], cfg["address"])


def default_water(config: dict, temp_c: float | None) -> WaterLevelSensor | None:
    if config["runtime"]["mode"] != "pi":
        return None
    return make_sensor(config, temp_c=temp_c)


def _append(path: Path, columns: list[str], row: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        if is_new:
            writer.writerow(columns)
        writer.writerow(row)


def read_sensors(
    config: dict,
    log_path: Path,
    aht_factory: Callable[[dict, str], object] = default_aht,
    water_factory: Callable[[dict, float | None], WaterLevelSensor | None] = default_water,
    water_log_path: Path | None = None,
    clock: Callable[[], str] = iso_now,
    synced: Callable[[], int] = clock_synced,
) -> list[dict]:
    """Read every sensor once, append the rows to the CSVs and return them."""
    timestamp, sync = clock(), synced()
    offsets = config["sensors"]
    rows = []
    for sensor_id in AHT_IDS:
        sensor = aht_factory(config, sensor_id)
        if sensor is None:
            got = {"temp_c": None, "rh_pct": None, "read_ok": 0, "reason": NO_HARDWARE}
        else:
            got = sensor.measure()
        if got["read_ok"]:
            got["temp_c"] = got["temp_c"] + float(offsets["temp_offset"])
            got["rh_pct"] = got["rh_pct"] + float(offsets["rh_offset"])
        row = {"timestamp": timestamp, "clock_synced": sync, "sensor_id": sensor_id, **got}
        _append(Path(log_path), SENSOR_COLUMNS,
                [row[c] if row[c] is not None else "" for c in SENSOR_COLUMNS])
        rows.append(row)

    source = config["water_level"].get("ultrasonic", {}).get("temp_source", "aht_lower")
    temp = next((r["temp_c"] for r in rows if r["sensor_id"] == source and r["read_ok"]), None)
    water_path = water_log_path or ROOT / config["water_level"]["log_file"]
    reading = {"distance_mm": None, "level_mm": None, "spread_mm": None,
               "samples": config["water_level"]["samples"], "valid": False, "temp_c_used": temp}
    try:
        sensor = water_factory(config, temp)
        if sensor is None:
            reading["reason"] = NO_HARDWARE
        else:
            reading = measure(sensor, config)
    except ConfigError as exc:
        reading["reason"] = f"config: {exc}"
    except (OSError, RuntimeError) as exc:
        reading["reason"] = f"error: {exc}"
    log_reading(water_path, reading, clock_synced=str(sync), timestamp=timestamp)
    rows.append({"timestamp": timestamp, "clock_synced": sync, "sensor_id": "water_level",
                 "read_ok": int(bool(reading["valid"])), **reading})
    return rows
