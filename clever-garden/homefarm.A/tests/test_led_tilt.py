"""Tests for pi/hw/led_tilt.py and pi/hw/interlock.py (no hardware, no sleeping).

Tolerance: angles are compared exactly or within 1e-6 deg (the interlock's rest tolerance);
bridge positions are exact sim values. All limits below are made-up test inputs, not
hardware values.
"""

import csv

import pytest

from pi.config_loader import ConfigError
from pi.hw.interlock import Interlock, InterlockError
from pi.hw.led_tilt import ServoTiltDriver, SimLedTiltDriver, make_tilt_driver

PARK_X = 0.0
CLOCK = "2026-01-01T00:00:00+09:00"


class FakeMotion:
    """Bridge on the x rail; position() raises until homed."""

    def __init__(self) -> None:
        self.x: float | None = None
        self.moves: list[float] = []

    def home(self) -> None:
        self.x = 0.0

    def move_to(self, x_mm: float) -> None:
        self.x = float(x_mm)
        self.moves.append(float(x_mm))

    def position(self) -> float:
        if self.x is None:
            raise RuntimeError("not homed")
        return self.x


def make_config(**tilt) -> dict:
    led_tilt = {
        "_status": "undecided",
        "driver": "sim",
        "bars": ["led1", "led3"],
        "angle_min_deg": -30.0,
        "angle_max_deg": 30.0,
        "home_deg": 0.0,
        "tilt_requires_park": True,
        "safe_while_moving_deg": None,
        "park_tolerance_mm": 0.5,
        "_validated": False,
    }
    led_tilt.update(tilt)
    return {"motion": {"park_x_mm": PARK_X}, "led_tilt": led_tilt}


@pytest.fixture
def rig(tmp_path):
    config = make_config()
    motion = FakeMotion()
    motion.home()
    tilt = make_tilt_driver(config)
    log = tmp_path / "logs" / "led_tilt.csv"
    return Interlock(motion, tilt, config, log, clock=lambda: CLOCK), motion, tilt, log


def test_make_tilt_driver_sim_servo_and_unknown():
    # was test_make_tilt_driver_sim_and_stub (RealLedTiltDriver -> ServoTiltDriver, 2026-11-21)
    assert isinstance(make_tilt_driver(make_config()), SimLedTiltDriver)
    real = make_tilt_driver(make_config(driver="servo_hwpwm", servo={"pulse_us_at_min_deg": None}))
    assert isinstance(real, ServoTiltDriver)
    with pytest.raises(ConfigError, match="led_tilt.servo"):
        real.set_angle("led1", 1.0)
    for old in ("stepper", "motor"):
        with pytest.raises(ConfigError, match="has no driver"):
            make_tilt_driver(make_config(driver=old))


def test_make_tilt_driver_null_driver_refuses():
    with pytest.raises(ConfigError, match="led_tilt.driver"):
        make_tilt_driver(make_config(driver=None))


def test_null_limits_refuse_at_construction(tmp_path):
    config = make_config(angle_min_deg=None, angle_max_deg=None)
    tilt = SimLedTiltDriver(["led1", "led3"], 0.0)
    with pytest.raises(ConfigError) as err:
        Interlock(FakeMotion(), tilt, config, tmp_path / "t.csv")
    assert "led_tilt.angle_min_deg" in str(err.value)
    assert "led_tilt.angle_max_deg" in str(err.value)


def test_bad_limits_refuse(tmp_path):
    tilt = SimLedTiltDriver(["led1", "led3"], 0.0)
    with pytest.raises(ConfigError, match="below"):
        Interlock(
            FakeMotion(), tilt, make_config(angle_min_deg=30.0), tmp_path / "t.csv"
        )
    with pytest.raises(ConfigError, match="home_deg"):
        Interlock(FakeMotion(), tilt, make_config(home_deg=45.0), tmp_path / "t.csv")


def test_no_tilt_motors_needs_no_limits(tmp_path):
    motion = FakeMotion()
    lock = Interlock(motion, None, make_config(angle_min_deg=None), tmp_path / "t.csv")
    lock.move_bridge(100.0)
    assert motion.moves == [100.0]
    with pytest.raises(InterlockError):
        lock.tilt("led1", 5.0)


def test_out_of_range_angle_refused(rig):
    lock, _, tilt, log = rig
    with pytest.raises(InterlockError, match="outside"):
        lock.tilt("led1", 31.0)
    assert tilt.angle("led1") == 0.0
    assert not log.exists()


def test_unknown_bar_refused(rig):
    lock, *_ = rig
    with pytest.raises(InterlockError, match="led2"):
        lock.tilt("led2", 5.0)


def test_tilt_while_not_parked_refused(rig):
    lock, motion, tilt, _ = rig
    motion.move_to(PARK_X + 0.6)
    with pytest.raises(InterlockError, match="park"):
        lock.tilt("led1", 5.0)
    assert tilt.angle("led1") == 0.0


def test_tilt_while_not_homed_refused(tmp_path):
    config = make_config()
    lock = Interlock(FakeMotion(), make_tilt_driver(config), config, tmp_path / "t.csv")
    with pytest.raises(InterlockError, match="position unknown"):
        lock.tilt("led1", 5.0)


def test_tilt_requires_park_null_park_x_refuses(tmp_path):
    config = make_config()
    config["motion"]["park_x_mm"] = None
    motion = FakeMotion()
    motion.home()
    lock = Interlock(motion, make_tilt_driver(config), config, tmp_path / "t.csv")
    with pytest.raises(ConfigError, match="motion.park_x_mm"):
        lock.tilt("led1", 5.0)


def test_valid_tilt_at_park_writes_csv_row(rig):
    lock, motion, tilt, log = rig
    motion.move_to(PARK_X + 0.4)
    lock.tilt("led1", 12.5)
    assert tilt.angle("led1") == 12.5
    raw = log.read_bytes()
    assert b"\r\n" not in raw
    rows = list(csv.reader(raw.decode("utf-8").splitlines()))
    assert rows[0] == ["time", "bar", "from_deg", "to_deg", "bridge_x_mm"]
    assert rows[1] == [CLOCK, "led1", "0.0", "12.5", str(PARK_X + 0.4)]
    assert len(rows) == 2


def test_bridge_move_refused_while_tilted(rig):
    lock, motion, _, _ = rig
    lock.tilt("led3", -10.0)
    assert lock.bars_at_rest() is False
    with pytest.raises(InterlockError, match="not at home"):
        lock.move_bridge(200.0)
    with pytest.raises(InterlockError):
        lock.park()
    assert motion.moves == []


def test_bridge_move_allowed_at_safe_angle(tmp_path):
    config = make_config(safe_while_moving_deg=-10.0)
    motion = FakeMotion()
    motion.home()
    lock = Interlock(motion, make_tilt_driver(config), config, tmp_path / "t.csv")
    lock.tilt("led3", -10.0)
    assert lock.bars_at_rest() is True
    lock.move_bridge(200.0)
    assert motion.moves == [200.0]


def test_home_tilt_then_move_bridge(rig):
    lock, motion, tilt, log = rig
    lock.tilt("led1", 20.0)
    lock.tilt("led3", -5.0)
    lock.home_tilt()
    assert tilt.angle("led1") == 0.0 and tilt.angle("led3") == 0.0
    lock.move_bridge(150.0)
    lock.park()
    assert motion.moves == [150.0, PARK_X]
    rows = list(csv.reader(log.read_text(encoding="utf-8").splitlines()))
    assert len(rows) == 1 + 2 + 2
    assert [r[1:4] for r in rows[3:]] == [
        ["led1", "20.0", "0.0"],
        ["led3", "-5.0", "0.0"],
    ]
