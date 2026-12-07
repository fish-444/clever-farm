"""Pi entry points (led_switch, sensor, main, hw_check) with fake devices; no hardware.

Values (schedule, temperatures, offsets) are made-up test inputs.
"""

import copy
import csv
import json
from datetime import datetime
from pathlib import Path

import pytest

from pi import hw_check, led_switch, sensor
from pi import main as main_mod
from pi.config_loader import ConfigError
from pi.hw.fake import FakeLampSwitch
from pi.hw.water_level import SimWaterLevelSensor

EXAMPLE = Path(__file__).resolve().parent.parent / "config" / "config.example.json"
CLOCK = "2026-01-01T12:00:00+09:00"


def example() -> dict:
    return copy.deepcopy(json.loads(EXAMPLE.read_text(encoding="utf-8")))


def write(tmp_path, config) -> Path:
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path


def test_apply_schedule_with_a_fake_lamp():
    config = example()
    config["led"]["schedule"].update(on="06:00", off="22:00")
    lamp = FakeLampSwitch()
    assert led_switch.apply_schedule(config, datetime(2026, 1, 1, 12, 0), lamp) is True
    assert led_switch.apply_schedule(config, datetime(2026, 1, 1, 22, 0), lamp) is False
    assert lamp.history == [True, False]
    config["led"]["schedule"].update(on="22:00", off="06:00")  # across midnight
    assert led_switch.apply_schedule(config, datetime(2026, 1, 1, 23, 30), lamp) is True
    assert led_switch.apply_schedule(config, datetime(2026, 1, 1, 12, 0), lamp) is False


def test_apply_schedule_refuses_a_null_schedule_and_null_active_low():
    config = example()
    with pytest.raises(ConfigError, match="led.schedule.on.*led.schedule.off"):
        led_switch.apply_schedule(config, datetime(2026, 1, 1, 12, 0), FakeLampSwitch())
    config["led"]["schedule"].update(on="06:00", off="22:00")
    config["runtime"]["mode"] = "pi"
    with pytest.raises(ConfigError, match="led.relay.active_low"):
        led_switch.apply_schedule(config, datetime(2026, 1, 1, 12, 0))


class FakeAht:
    def __init__(self, temp, rh, ok=True):
        self.temp, self.rh, self.ok = temp, rh, ok

    def measure(self):
        if not self.ok:
            return {"temp_c": None, "rh_pct": None, "read_ok": 0, "reason": "busy"}
        return {"temp_c": self.temp, "rh_pct": self.rh, "read_ok": 1, "reason": ""}


def test_read_sensors_passes_the_lower_temperature_to_the_water_level(tmp_path):
    config = example()
    config["sensors"]["temp_offset"] = -0.5
    config["water_level"].update(mount_height_mm=400.0, min_range_mm=20.0)
    fakes = {"aht_upper": FakeAht(24.0, 55.0, ok=False), "aht_lower": FakeAht(19.0, 60.0)}
    seen = {}

    def water(cfg, temp):
        seen["temp"] = temp
        return SimWaterLevelSensor(level_mm=120.0, mount_height_mm=400.0)

    log, water_log = tmp_path / "sensor.csv", tmp_path / "water_level.csv"
    rows = sensor.read_sensors(config, log, aht_factory=lambda c, s: fakes[s], water_factory=water,
                               water_log_path=water_log, clock=lambda: CLOCK, synced=lambda: 0)
    assert seen["temp"] == pytest.approx(18.5)
    assert [r["sensor_id"] for r in rows] == ["aht_upper", "aht_lower", "water_level"]
    assert all(r["clock_synced"] == 0 for r in rows)
    lines = list(csv.reader(log.read_text(encoding="utf-8").splitlines()))
    assert lines[0] == sensor.SENSOR_COLUMNS
    assert lines[1] == [CLOCK, "0", "aht_upper", "", "", "0", "busy"]
    assert lines[2] == [CLOCK, "0", "aht_lower", "18.5", "60.0", "1", ""]
    water_rows = list(csv.reader(water_log.read_text(encoding="utf-8").splitlines()))
    # the sim sensor ignores the temperature, so temp_c_used stays blank (UltrasonicSensor records it)
    assert water_rows[1][1] == "0" and water_rows[1][3] == "120.0" and water_rows[1][8] == ""


def test_read_sensors_keeps_going_on_a_null_water_key(tmp_path):
    config = example()  # mount_height_mm is null
    rows = sensor.read_sensors(config, tmp_path / "s.csv", aht_factory=lambda c, s: FakeAht(20, 50),
                               water_factory=lambda c, t: SimWaterLevelSensor(0, 0),
                               water_log_path=tmp_path / "w.csv", clock=lambda: CLOCK, synced=lambda: 1)
    assert rows[-1]["read_ok"] == 0 and "water_level.mount_height_mm" in rows[-1]["reason"]
    assert (tmp_path / "w.csv").exists()


def test_main_sensor_only_runs_the_sensor_step(tmp_path, capsys):
    config = example()
    config["transfer"]["ssh_key_path"] = None
    data = tmp_path / "data"
    assert main_mod.main(["--config", str(write(tmp_path, config)), "--sensor-only"], data_root=data) == 0
    out = json.loads(capsys.readouterr().out)
    assert list(out["steps"]) == ["sensor"] and out["mode"] == "sensor_only"
    assert out["steps"]["sensor"]["read_ok"] == {"aht_upper": 0, "aht_lower": 0, "water_level": 0}
    assert (data / "logs" / "sensor.csv").exists() and (data / "logs" / "water_level.csv").exists()
    assert (data / "logs" / "main.jsonl").exists()


def test_main_skips_capture_while_the_clock_is_not_synced(tmp_path):
    config = example()
    summary = main_mod.run(config, sensor_only=False, data_root=tmp_path, synced=lambda: 0,
                           clock=lambda: CLOCK)
    assert list(summary["steps"]) == ["capture", "led_check", "sensor", "alert"]
    assert summary["steps"]["capture"] == {"status": "skipped", "reason": "clock_not_synced"}
    # was CAPTURE_TODO (camera capture implemented in prompt 02, 2026-11-22): pc_sim has no cameras
    synced = main_mod.run(config, False, tmp_path, synced=lambda: 1, clock=lambda: CLOCK)
    assert synced["steps"]["capture"]["reason"] == main_mod.NO_CAMERAS
    config["clock"]["require_sync_for_capture"] = False
    assert main_mod.run(config, False, tmp_path, synced=lambda: 0)["steps"]["capture"]["reason"] == main_mod.NO_CAMERAS


def test_hw_check_pins_and_sim_rail_jog(tmp_path, capsys, monkeypatch):
    path = write(tmp_path, example())
    assert hw_check.main(["pins", "--config", str(path)], log_dir=tmp_path) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    broken = example()
    broken["motion"]["dc"]["in_b_gpio"] = 17
    (tmp_path / "b").mkdir()
    assert hw_check.main(["pins", "--config", str(write(tmp_path / "b", broken))], log_dir=tmp_path) == 1
    assert "GPIO17 used twice" in json.loads(capsys.readouterr().out)["errors"][0]
    monkeypatch.setattr(hw_check, "ROOT", tmp_path)
    argv = ["rail", "--sim", "--config", str(path), "--jog", "+", "--seconds", "1", "--duty", "0.5"]
    assert hw_check.main(argv, log_dir=tmp_path) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["pin_driven"] == "in_a" and out["home_end_known"] is False
    for bad in (["--seconds", "3", "--duty", "0.5"], ["--seconds", "1", "--duty", "0.7"]):
        code = hw_check.main(["rail", "--sim", "--config", str(path), "--jog", "-", *bad], log_dir=tmp_path)
        assert code == 4
        capsys.readouterr()
    monkeypatch.setattr(hw_check, "LOG_DIR", tmp_path)
    argv = ["rail", "--sim", "--config", str(path), "--measure-speed", "--dir", "-", "--seconds", "2",
            "--duty", "0.5", "--distance-mm", "30"]
    assert hw_check.main(argv, log_dir=tmp_path) == 0
    assert json.loads(capsys.readouterr().out)["speed_mm_s"] == 15.0
    assert (tmp_path / hw_check.SPEED_FILE).exists()
    assert json.loads(path.read_text(encoding="utf-8"))["motion"]["dc"]["speed_mm_s"]["-"] is None


def test_hw_check_relay_probe_and_servo_window(tmp_path, capsys):
    path = write(tmp_path, example())
    code = hw_check.main(["relay", "--sim", "--config", str(path), "--answer", "l"], log_dir=tmp_path)
    assert code == 0
    assert json.loads(capsys.readouterr().out)["suggest"] == {"led.relay.active_low": True}
    code = hw_check.main(["servo", "--sim", "--sysfs-root", str(tmp_path), "--config", str(path),
                          "--bar", "led1", "--pulse-us", "2400"], log_dir=tmp_path)
    assert code == 4 and "--wide" in json.loads(capsys.readouterr().out)["error"]
    code = hw_check.main(["servo", "--sim", "--sysfs-root", str(tmp_path), "--config", str(path),
                          "--bar", "led1", "--sweep"], log_dir=tmp_path)
    assert code == 4 and "led_tilt.angle_min_deg" in json.loads(capsys.readouterr().out)["error"]
