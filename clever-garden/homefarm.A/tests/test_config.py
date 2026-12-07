import copy
import json
from pathlib import Path

import pytest

from pi.config_loader import (
    ConfigError,
    load_config,
    merge_missing,
    require,
    validate_config,
)

EXAMPLE = Path(__file__).resolve().parent.parent / "config" / "config.example.json"


def test_example_config_passes():
    assert load_config(EXAMPLE)["device_id"] == "homefarm-a"


def _break_missing_key(config):
    del config["device_id"]


def _break_led_control(config):
    config["led"]["control"] = "magic"


def _break_secret_key(config):
    config["transfer"]["api_token"] = ""


def _break_alert_channel(config):
    config["alerts"]["channel"] = "sms"


def _break_transfer_method(config):
    config["transfer"]["method"] = "pi_push"


def _break_missing_transfer(config):
    del config["transfer"]


@pytest.mark.parametrize(
    "break_it",
    [
        _break_missing_key,
        _break_led_control,
        _break_secret_key,
        _break_alert_channel,
        _break_transfer_method,
        _break_missing_transfer,
    ],
)
def test_broken_config_fails(break_it):
    config = copy.deepcopy(json.loads(EXAMPLE.read_text(encoding="utf-8")))
    break_it(config)
    with pytest.raises(ConfigError):
        validate_config(config)


def test_alert_channel_may_be_null():
    config = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    config["alerts"]["channel"] = None
    validate_config(config)


def test_ssh_key_path_is_not_a_secret_name():
    config = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    config["transfer"]["ssh_key_path"] = "C:/Users/someone/.ssh/homefarm_ed25519"
    validate_config(config)


def test_example_has_no_agent_or_upload_block():
    config = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    assert "agent" not in config and "upload" not in config


def test_step1_wiring_keys_validate():
    config = load_config(EXAMPLE)
    assert config["led"]["relay"]["in1_gpio"] == 17 and config["led"]["control"] == "relay"
    assert config["led_tilt"]["servo"]["gpio"] == {"led1": 18, "led3": 19}
    assert config["motion"]["driver"] == "dc_timed" and config["motion"]["dc"]["max_duty"] == 0.6
    assert config["water_level"]["ultrasonic"]["trig_gpio"] == 5
    assert config["clock"]["require_sync_for_capture"] is True and config["rtc"]["installed"] is False
    for value in ({"led1": 1000, "led3": 2000}, 1000, None):
        changed = copy.deepcopy(config)
        changed["led_tilt"]["servo"]["pulse_us_at_min_deg"] = value
        validate_config(changed)


@pytest.mark.parametrize(
    "path, value, message",
    [
        (("motion", "dc", "in_a_gpio"), 5, "GPIO5 used twice"),
        (("water_level", "ultrasonic", "echo_gpio"), 3, "collides with I2C1"),
        (("led", "relay", "in2_gpio"), 23, "collides with I2C3"),
        (("led_tilt", "servo", "gpio", "led3"), 12, "both on PWM0"),
        (("led_tilt", "servo", "gpio", "led1"), 17, "not a hardware PWM pin"),
        (("led_tilt", "servo", "pwm_channel", "led1"), 1, "pwm_channel.led1 = 1"),
    ],
)
def test_pin_check_refuses(path, value, message):
    config = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    node = config
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    with pytest.raises(ConfigError, match=message):
        validate_config(config)


@pytest.mark.parametrize(
    "path, value",
    [
        (("motion", "driver"), "stepper"),
        (("water_level", "sensor_type"), "tof"),
        (("led", "control"), "gpio_mosfet"),
        (("motion", "steps_per_mm_x"), None),
        (("led", "gpio_pin"), 17),
    ],
)
def test_removed_values_are_refused(path, value):
    config = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    config[path[0]][path[1]] = value
    with pytest.raises(ConfigError):
        validate_config(config)


def test_step1_pack_keys_validate():
    config = load_config(EXAMPLE)
    assert {config["camera_lock"][cam]["orientation"] for cam in ("cam01", "cam02")} == {"long_side_along_y"}
    assert config["camera_lock"]["cam01"]["height"] == 720
    assert config["rig"]["cam_y_mm"] == {"cam01": 100, "cam02": 200}
    assert config["scan"]["carriage_sensor"] == "aht_upper"
    assert {20, 45} <= set(config["rail_calibration"]["pair_spacing_mm"])
    assert set(config["depth"]["pair_spacings_mm"]) <= set(config["rail_calibration"]["pair_spacing_mm"])
    assert config["calibration"]["auto_activate"] is False
    assert config["ambient"]["rule"] == "LED only during capture"
    filled = copy.deepcopy(config)
    filled["photometric"]["lamp_state_for_capture"] = {"relay_on": True, "led1_deg": 0, "led3_deg": 0}
    filled["photometric"]["cam01"].update(exposure=100, white_balance=4600, gain=0)
    filled["color_ref"].update(type="grey_card", position="front_left", patch_values=[[128, 128, 128]])
    filled["flat_field"]["calib_id"] = "ff_000"
    validate_config(filled)


@pytest.mark.parametrize(
    "path, value",
    [
        (("camera_lock", "cam01", "orientation"), "sideways"),
        (("mosaic", "blend"), "average"),
        (("depth", "max_disparity_px"), 250),  # SGBM needs a multiple of 16
        (("step1", "color_drift_unit"), "deltaE76"),
        (("ambient", "rule"), "any light"),
        (("photometric", "lamp_state_for_capture"), {"relay_on": True}),
    ],
)
def test_step1_pack_bad_values_fail(path, value):
    config = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    node = config
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    with pytest.raises(ConfigError):
        validate_config(config)
    del node[path[-1]]  # a missing required key fails too
    with pytest.raises(ConfigError):
        validate_config(config)


def test_require_names_a_null_step1_key():
    config = load_config(EXAMPLE)
    with pytest.raises(ConfigError) as err:
        require(config, ["depth.max_plant_height_mm", "depth.max_disparity_px", "mosaic.cell_mm",
                         "photometric.cam02.exposure"])
    message = str(err.value)
    assert "depth.max_plant_height_mm" in message and "mosaic.cell_mm" in message
    assert "photometric.cam02.exposure" in message and "max_disparity_px" not in message


def test_merge_keeps_owner_values_and_converges():
    example = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    local = copy.deepcopy(example)
    del local["depth"], local["rig"]["cam_y_mm"], local["camera_lock"]["cam02"]["orientation"]
    local["rig"]["camera_gap_spacing_mm"] = 101.5  # owner-filled
    local["motion"]["dc"]["duty"] = 0.45  # owner-filled
    local["capture"]["times"] = ["09:30", "17:30"]  # owner's value, whatever it is
    added = merge_missing(local, example)
    assert set(added) == {"depth", "rig.cam_y_mm", "camera_lock.cam02.orientation"}
    assert local["rig"]["camera_gap_spacing_mm"] == 101.5 and local["motion"]["dc"]["duty"] == 0.45
    assert local["capture"]["times"] == ["09:30", "17:30"]
    validate_config(local)
    assert merge_missing(local, example) == []


def test_unreadable_file_fails(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "missing.json")
