"""Tests for pi/hw/water_level.py (no hardware, no sleeping).

Tolerance: noise-free and injected readings are compared within 1e-9 mm; the noisy check
allows 1 mm on the median (noise sigma 0.5 mm, 7 samples, fixed seed). All heights and
ranges below are made-up test inputs, not hardware values.
"""

import csv

import pytest

from pi.config_loader import ConfigError
from pi.hw.water_level import (
    LOG_COLUMNS,
    ReadingError,
    SimWaterLevelSensor,
    UltrasonicSensor,
    log_reading,
    make_sensor,
    measure,
)

MOUNT = 400.0


def make_config(**water) -> dict:
    block = {
        "_status": "undecided",
        "sensor_type": "ultrasonic",
        "mount_height_mm": MOUNT,
        "samples": 7,
        "min_range_mm": 30.0,
        "max_spread_mm": 5,
        "_validated": False,
    }
    block.update(water)
    return {"water_level": block}


def test_median_rejects_one_outlier():
    readings = [250.0, 251.0, 249.0, 250.5, 249.5, 250.0, 380.0]
    sensor = SimWaterLevelSensor(level_mm=0.0, mount_height_mm=MOUNT, readings=readings)
    result = measure(sensor, make_config(max_spread_mm=200))
    assert result["distance_mm"] == pytest.approx(250.0, abs=1e-9)
    assert result["level_mm"] == pytest.approx(150.0, abs=1e-9)
    assert result["samples"] == 7
    assert result["readings"] == readings
    assert result["valid"] is True and result["reason"] == ""


def test_noisy_sim_level():
    sensor = SimWaterLevelSensor(
        level_mm=120.0, mount_height_mm=MOUNT, noise_mm=0.5, seed=3
    )
    result = measure(sensor, make_config())
    assert result["level_mm"] == pytest.approx(120.0, abs=1.0)
    assert result["valid"] is True


def test_spread_flag():
    readings = [250.0, 250.0, 250.0, 250.0, 250.0, 250.0, 260.0]
    result = measure(SimWaterLevelSensor(0.0, MOUNT, readings=readings), make_config())
    assert result["spread_mm"] == pytest.approx(10.0, abs=1e-9)
    assert result["valid"] is False and result["reason"] == "spread"


def test_below_min_range_flag():
    readings = [29.0, 30.0, 30.0, 30.0, 30.0, 30.0, 30.0]
    result = measure(SimWaterLevelSensor(0.0, MOUNT, readings=readings), make_config())
    assert result["valid"] is False and result["reason"] == "below_min_range"


def test_both_flags_joined():
    readings = [10.0, 30.0, 30.0, 30.0, 30.0, 30.0, 40.0]
    result = measure(SimWaterLevelSensor(0.0, MOUNT, readings=readings), make_config())
    assert result["reason"] == "spread;below_min_range"


def test_null_mount_height_refuses():
    sensor = SimWaterLevelSensor(0.0, MOUNT)
    with pytest.raises(ConfigError, match="water_level.mount_height_mm"):
        measure(sensor, make_config(mount_height_mm=None))


def test_make_sensor_and_refusals():
    # was test_make_sensor_stubs_and_refusals (TofSensor removed, UltrasonicSensor implemented)
    sensor = make_sensor(make_config(sensor_type="ultrasonic"), temp_c=20.0)
    assert isinstance(sensor, UltrasonicSensor) and sensor.temp_c_used == 20.0
    with pytest.raises(ConfigError, match="water_level.ultrasonic.trig_gpio"):
        sensor.read_distance_mm()
    with pytest.raises(ReadingError, match="no_temp"):
        make_sensor(make_config()).read_distance_mm()
    with pytest.raises(ConfigError, match="water_level.sensor_type"):
        make_sensor(make_config(sensor_type=None))
    for kind in ("sim", "tof"):
        with pytest.raises(ConfigError, match="not allowed"):
            make_sensor(make_config(sensor_type=kind))


def test_failed_pings_are_kept_as_invalid_samples():
    readings = [250.0, None, 250.0, 251.0, None, 249.0, 250.0]
    result = measure(SimWaterLevelSensor(0.0, MOUNT, readings=readings), make_config())
    assert result["readings"] == readings and result["samples"] == 7
    assert result["distance_mm"] == pytest.approx(250.0, abs=1e-9)
    assert result["valid"] is False and result["reason"] == "echo_timeout"
    none = measure(SimWaterLevelSensor(0.0, MOUNT, readings=[None] * 7), make_config())
    assert none["distance_mm"] is None and none["level_mm"] is None and none["reason"] == "echo_timeout"


def test_log_file_header_and_rows(tmp_path):
    path = tmp_path / "data" / "logs" / "water_level.csv"
    good = measure(SimWaterLevelSensor(100.0, MOUNT), make_config())
    bad = measure(SimWaterLevelSensor(0.0, MOUNT, readings=[20.0] * 7), make_config())
    log_reading(path, good, clock_synced="1", timestamp="2026-01-01T00:00:00+09:00")
    log_reading(path, bad, clock_synced="0", timestamp="2026-01-01T00:10:00+09:00")
    raw = path.read_bytes()
    assert b"\r\n" not in raw
    rows = list(csv.reader(raw.decode("utf-8").splitlines()))
    assert rows[0] == LOG_COLUMNS
    assert rows[0] == [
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
    assert rows[1] == [
        "2026-01-01T00:00:00+09:00",
        "1",
        "300.0",
        "100.0",
        "0.0",
        "7",
        "1",
        "",
        "",
    ]
    assert rows[2][1] == "0" and rows[2][6] == "0" and rows[2][7] == "below_min_range"
    assert len(rows) == 3
