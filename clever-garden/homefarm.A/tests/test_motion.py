import json

import calib_synth as synth
import numpy as np
import pytest

from pi.config_loader import ConfigError
from pi.hw.dc_rail import DcRailDriver
from pi.hw.fake import SimDriver
from pi.hw.motion import make_driver, park, rail_grid, rail_visits


def _config(tmp_path, **motion):
    config = json.loads(synth.write_config(tmp_path).read_text(encoding="utf-8"))
    config["motion"].update(motion)
    return config


def test_every_move_waits_the_settle_time():
    waits = []
    driver = SimDriver(100, settle_s=1.5, sleep=waits.append)
    driver.home()
    driver.move_to(40)
    driver.move_to(100)
    assert waits == [1.5, 1.5, 1.5]
    assert driver.position() == 100.0


def test_sim_driver_refuses_moves_outside_travel_or_before_homing():
    driver = SimDriver(100, settle_s=0, sleep=lambda s: None)
    with pytest.raises(RuntimeError):
        driver.move_to(10)
    driver.home()
    with pytest.raises(ValueError):
        driver.move_to(101)


def test_injected_errors_depend_on_x_only_and_backlash_on_direction():
    driver = SimDriver(200, settle_s=0, sleep=lambda s: None, sag_mm=3.0, drift_y_mm=1.0,
                       yaw_deg=0.4, backlash_mm=0.4)
    driver.home()
    assert np.allclose(driver.true_offset(), 0)
    driver.move_to(200)
    assert driver.true_offset() == pytest.approx([-0.2, 1.0, -3.0])
    driver.move_to(100)  # reached moving toward -x: the bridge stops short on the + side
    assert driver.true_offset() == pytest.approx([0.2, 0.5, -0.75])
    assert np.degrees(np.linalg.norm(__import__("cv2").Rodrigues(driver.true_rotation())[0])) == pytest.approx(0.2)


def test_dc_driver_refuses_homing_while_keys_are_null(tmp_path):
    # was test_stepper_driver_is_a_stub (StepperDriver removed 2026-11-21, D34)
    driver = DcRailDriver(_config(tmp_path)["motion"], sleep=lambda s: None, log_path=tmp_path / "m.csv")
    with pytest.raises(ConfigError, match="motion.home_end.*motion.dc.home_drive_s.*motion.dc.duty"):
        driver.home()
    with pytest.raises(RuntimeError, match="not homed"):
        driver.move_to(0)


def test_make_driver_names_the_null_keys(tmp_path):
    with pytest.raises(ConfigError, match="motion.driver.*motion.x_travel_mm"):
        make_driver(_config(tmp_path, driver=None))
    driver = make_driver(_config(tmp_path, driver="sim", x_travel_mm=100))
    assert isinstance(driver, SimDriver) and driver.settle_s == 1.5
    assert isinstance(make_driver(_config(tmp_path, x_travel_mm=100)), DcRailDriver)  # example: dc_timed
    with pytest.raises(ConfigError, match="'stepper' has no driver"):
        make_driver(_config(tmp_path, driver="stepper", x_travel_mm=100))


def test_rail_grid_steps_over_the_full_travel_and_visits_both_ways(tmp_path):
    config = _config(tmp_path, x_travel_mm=120)
    assert rail_grid(config) == [0, 50, 100, 120]
    visits = rail_visits(config)
    assert [(v["pos_idx"], v["direction"]) for v in visits] == [
        (0, "+"), (1, "+"), (2, "+"), (3, "+"), (3, "-"), (2, "-"), (1, "-"), (0, "-")]
    assert [v["approach_x_mm"] for v in visits[:2]] == [0.0, 30]  # clamped at the travel end
    assert visits[5]["approach_x_mm"] == 120  # 100 + 20
    config["rail_calibration"]["both_directions"] = False
    assert len(rail_visits(config)) == 4


def test_park_needs_the_park_position(tmp_path):
    driver = SimDriver(100, settle_s=0, sleep=lambda s: None)
    driver.home()
    with pytest.raises(ConfigError, match="motion.park_x_mm"):
        park(driver, _config(tmp_path))
    assert park(driver, _config(tmp_path, park_x_mm=100)) == 100 and driver.position() == 100
