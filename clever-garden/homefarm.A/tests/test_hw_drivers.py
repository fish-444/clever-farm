"""Step-1 drivers without hardware: fake sysfs under tmp_path, fake gpiozero/lgpio/smbus objects.

Tolerance: pulse and duty values are exact integers (ns); distances within 1e-6 mm; AHT20
conversions within 1e-3. All pin numbers come from the example config; every pulse, speed,
duty, time and temperature below is a made-up test input, not a homefarm value.
"""

import csv
import types
from typing import ClassVar

import pytest

from pi.config_loader import ConfigError
from pi.hw.dc_rail import DcRailDriver, RailTimeout
from pi.hw.led_tilt import ServoTiltDriver
from pi.hw.real import Aht20, RelayLamp, SensorReadError, aht20_convert, aht20_crc8
from pi.hw.water_level import (
    ReadingError,
    UltrasonicSensor,
    echo_to_mm,
    measure,
    speed_of_sound_m_s,
)

# -- servo ---------------------------------------------------------------------------------


def tilt_cfg(**servo) -> dict:
    block = {"gpio": {"led1": 18, "led3": 19}, "pwm_chip": None, "pwm_channel": {"led1": 0, "led3": 1},
             "freq_hz": 50, "pulse_us_at_min_deg": 1000, "pulse_us_at_max_deg": 2000,
             "move_time_s": 0.3, "hold_signal": True}
    block.update(servo)
    return {"driver": "servo_hwpwm", "bars": ["led1", "led3"], "angle_min_deg": -30.0,
            "angle_max_deg": 30.0, "home_deg": 0.0, "servo": block}


@pytest.fixture
def sysfs(tmp_path):
    root = tmp_path / "pwm"
    one = root / "pwmchip0"  # a 1-channel chip that auto-detect must skip
    one.mkdir(parents=True)
    (one / "npwm").write_text("1\n")
    chip = root / "pwmchip2"
    chip.mkdir()
    (chip / "npwm").write_text("2\n")
    (chip / "export").write_text("")
    for ch in (0, 1):
        d = chip / f"pwm{ch}"
        d.mkdir()
        for name in ("period", "duty_cycle", "enable"):
            (d / name).write_text("0\n")
    return root


def test_servo_angle_to_pulse_to_duty_and_sysfs_files(sysfs):
    waits = []
    servo = ServoTiltDriver(tilt_cfg(), sysfs_root=sysfs, sleep=waits.append)
    assert servo.chip().name == "pwmchip2"
    assert servo.pulse_us("led1", 15.0) == pytest.approx(1750.0)
    servo.set_angle("led1", 15.0)
    pwm0 = sysfs / "pwmchip2" / "pwm0"
    assert (pwm0 / "period").read_text() == "20000000"
    assert (pwm0 / "duty_cycle").read_text() == "1750000"
    assert (pwm0 / "enable").read_text() == "1"
    assert waits == [0.3] and servo.angle("led1") == 15.0
    servo.home()
    assert (sysfs / "pwmchip2" / "pwm1" / "duty_cycle").read_text() == "1500000"
    # a new process reads the last command back from sysfs (still a command, not a measurement)
    fresh = ServoTiltDriver(tilt_cfg(), sysfs_root=sysfs, sleep=lambda s: None)
    assert fresh.angle("led3") == pytest.approx(0.0)
    fresh.release("led3")
    assert (sysfs / "pwmchip2" / "pwm1" / "enable").read_text() == "0"
    with pytest.raises(RuntimeError, match="no angle commanded"):
        ServoTiltDriver(tilt_cfg(), sysfs_root=sysfs).angle("led3")


def test_servo_clamps_to_the_limits_and_per_bar_mapping(sysfs):
    servo = ServoTiltDriver(tilt_cfg(pulse_us_at_min_deg={"led1": 1000, "led3": 2000},
                                     pulse_us_at_max_deg={"led1": 2000, "led3": 1000}),
                            sysfs_root=sysfs, sleep=lambda s: None)
    servo.set_angle("led1", 45.0)
    assert servo.angle("led1") == 30.0
    assert (sysfs / "pwmchip2" / "pwm0" / "duty_cycle").read_text() == "2000000"
    assert servo.pulse_us("led3", 30.0) == pytest.approx(1000.0)  # mirrored servo


def test_servo_refuses_null_mapping_limits_and_move_time(sysfs):
    with pytest.raises(ConfigError, match="led_tilt.servo.pulse_us_at_min_deg"):
        ServoTiltDriver(tilt_cfg(pulse_us_at_min_deg=None), sysfs_root=sysfs).set_angle("led1", 0)
    cfg = tilt_cfg()
    cfg["angle_max_deg"] = None
    with pytest.raises(ConfigError, match="led_tilt.angle_max_deg"):
        ServoTiltDriver(cfg, sysfs_root=sysfs).set_angle("led1", 0)
    with pytest.raises(ConfigError, match="led_tilt.servo.move_time_s"):
        ServoTiltDriver(tilt_cfg(move_time_s=None), sysfs_root=sysfs).set_angle("led1", 0)
    assert (sysfs / "pwmchip2" / "pwm0" / "enable").read_text() == "0\n"  # nothing written


def test_servo_without_a_two_channel_chip_names_the_overlay(tmp_path):
    with pytest.raises(RuntimeError, match="dtoverlay=pwm-2chan,pin=18,func=2,pin2=19,func2=2"):
        ServoTiltDriver(tilt_cfg(), sysfs_root=tmp_path).chip()


# -- relay ---------------------------------------------------------------------------------


class FakeOutputDevice:
    made: ClassVar[list] = []

    def __init__(self, pin, active_high=True, initial_value=None):
        self.pin, self.active_high, self.initial_value = pin, active_high, initial_value
        self.value = 0
        FakeOutputDevice.made.append(self)

    def on(self):
        self.value = 1

    def off(self):
        self.value = 0


def test_relay_honours_active_low_and_refuses_null():
    relay = {"in1_gpio": 17, "in2_gpio": 27, "active_low": True}
    lamp = RelayLamp(relay, device_factory=FakeOutputDevice)
    lamp.set(True)
    device = FakeOutputDevice.made[-1]
    assert device.pin == 17 and device.active_high is False and device.initial_value is None
    assert device.value == 1 and lamp.is_on() is True
    lamp.set(False)
    assert device.value == 0 and lamp.is_on() is False
    RelayLamp({**relay, "active_low": False}, device_factory=FakeOutputDevice).set(True)
    assert FakeOutputDevice.made[-1].active_high is True
    with pytest.raises(ConfigError, match="led.relay.active_low"):
        RelayLamp({**relay, "active_low": None}, device_factory=FakeOutputDevice)


# -- DC rail -------------------------------------------------------------------------------


class FakeMotor:
    def __init__(self, forward, backward, pwm):
        self.pins = (forward, backward)
        self.calls = []

    def forward(self, speed):
        self.calls.append(("a", speed))

    def backward(self, speed):
        self.calls.append(("b", speed))

    def stop(self):
        self.calls.append(("stop", 0))


class FakeTimer:
    armed: ClassVar[list] = []

    def __init__(self, interval, function):
        self.interval, self.function, self.cancelled = interval, function, False
        FakeTimer.armed.append(self)

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def motion_cfg(**dc) -> dict:
    block = {"in_a_gpio": 22, "in_b_gpio": 16, "max_duty": 0.6, "duty": 0.5,
             "speed_mm_s": {"+": 20.0, "-": 25.0}, "home_drive_s": 4.0, "move_timeout_factor": 1.5}
    block.update(dc)
    return {"driver": "dc_timed", "x_travel_mm": 300.0, "home_end": "a", "park_x_mm": 0.0,
            "settle_s": 0.0, "dc": block}


def rail(tmp_path, cfg=None, sleep=None):
    clock = Clock()

    def default_sleep(s):
        clock.t += s

    driver = DcRailDriver(cfg or motion_cfg(), sleep=sleep or default_sleep, motor_factory=FakeMotor,
                          timer_factory=FakeTimer, monotonic=clock, log_path=tmp_path / "motion.csv",
                          clock=lambda: "2026-01-01T00:00:00+09:00", synced=lambda: 0)
    return driver, clock


def rows(path):
    return list(csv.reader(path.read_text(encoding="utf-8").splitlines()))


def test_rail_run_time_direction_and_log(tmp_path):
    driver, clock = rail(tmp_path)
    driver.home()
    motor = driver._motor
    assert motor.pins == (22, 16)
    assert motor.calls[:2] == [("a", 0.5), ("stop", 0)]  # home_end "a": A-IA toward home
    assert clock.t == pytest.approx(4.0) and driver.position() == 0.0 and driver.estimated
    driver.move_to(100.0)
    assert motor.calls[-2:] == [("b", 0.5), ("stop", 0)]
    assert clock.t == pytest.approx(4.0 + 100 / 20)
    driver.move_to(50.0)
    assert clock.t == pytest.approx(4.0 + 5.0 + 50 / 25)
    assert FakeTimer.armed[-1].interval == pytest.approx(2.0 * 1.5) and FakeTimer.armed[-1].cancelled
    log = rows(tmp_path / "motion.csv")
    assert log[0] == ["timestamp", "clock_synced", "from_mm", "to_mm", "direction", "duty",
                      "duration_s", "result", "reason"]
    assert log[1][1:] == ["0", "", "0.0", "home", "0.5", "4.0", "ok", ""]
    assert log[2][2:8] == ["0.0", "100.0", "+", "0.5", "5.0", "ok"]
    assert len(log) == 4
    with pytest.raises(ValueError, match="outside"):
        driver.move_to(301.0)


def test_rail_duty_never_exceeds_max_duty(tmp_path):
    driver, _ = rail(tmp_path, motion_cfg(duty=0.9))
    driver.home()
    assert all(speed <= 0.6 for _, speed in driver._motor.calls)
    assert driver._motor.calls[0] == ("a", 0.6)
    assert rows(tmp_path / "motion.csv")[1][-1] == "duty_clamped"
    assert driver.clamp_duty(5) == 0.6 and driver.clamp_duty(-1) == 0.0


def test_rail_timeout_stops_the_motor_and_forgets_the_position(tmp_path):
    clock_box = {}

    def hang(s):  # the process stalls far past the run time
        clock_box["clock"].t += s * 10

    driver, clock = rail(tmp_path, sleep=hang)
    clock_box["clock"] = clock
    with pytest.raises(RailTimeout, match="position unknown"):
        driver.home()
    assert driver._motor.calls[-1] == ("stop", 0)
    assert rows(tmp_path / "motion.csv")[1][7] == "timeout"
    with pytest.raises(RuntimeError, match="not homed"):
        driver.position()
    # the watchdog itself stops the motor when it fires
    watchdog = FakeTimer.armed[-1]
    assert watchdog.interval == pytest.approx(4.0 * 1.5)
    driver._motor.calls.clear()
    watchdog.function()
    assert driver._motor.calls == [("stop", 0)]


def test_rail_homing_needs_home_drive_s_and_speed(tmp_path):
    driver, _ = rail(tmp_path, motion_cfg(home_drive_s=None))
    with pytest.raises(ConfigError, match="motion.dc.home_drive_s"):
        driver.home()
    assert driver._motor is None  # nothing was driven
    driver, _ = rail(tmp_path, motion_cfg(speed_mm_s={"+": None, "-": 25.0}))
    driver.home()
    with pytest.raises(ConfigError, match=r"motion.dc.speed_mm_s.\+"):
        driver.move_to(10.0)
    with pytest.raises(ConfigError, match="motion.dc.max_duty"):
        rail(tmp_path, motion_cfg(max_duty=None))


def test_rail_stop_runs_on_an_exception(tmp_path):
    def boom(s):
        raise KeyboardInterrupt

    driver, _ = rail(tmp_path, sleep=boom)
    with pytest.raises(KeyboardInterrupt):
        driver.home()
    assert driver._motor.calls[-1] == ("stop", 0)
    assert rows(tmp_path / "motion.csv")[1][7] == "error"
    assert FakeTimer.armed[-1].cancelled


# -- ultrasonic ----------------------------------------------------------------------------


def fake_lgpio(echo_us: float | None):
    """lgpio stand-in: the trigger fires the echo callbacks with ns ticks (or no falling edge)."""
    state = {"callbacks": [], "calls": []}

    def callback(handle, gpio, edge, func):
        state["callbacks"].append(func)
        return types.SimpleNamespace(cancel=lambda: state["callbacks"].remove(func))

    def gpio_trigger(handle, gpio, pulse_us, level):
        state["calls"].append(("trigger", gpio, pulse_us, level))
        for func in list(state["callbacks"]):
            func(0, 6, 1, 5_000_000)
            if echo_us is not None:
                func(0, 6, 0, 5_000_000 + int(echo_us * 1000))

    module = types.SimpleNamespace(
        BOTH_EDGES=3,
        gpiochip_open=lambda chip: 1,
        gpiochip_close=lambda h: None,
        gpio_claim_output=lambda h, gpio, level: state["calls"].append(("out", gpio)),
        gpio_claim_alert=lambda h, gpio, edge: state["calls"].append(("alert", gpio)),
        callback=callback,
        gpio_trigger=gpio_trigger,
    )
    return module, state


def water_cfg(**ultrasonic) -> dict:
    block = {"trig_gpio": 5, "echo_gpio": 6, "temp_source": "aht_lower", "echo_timeout_ms": 5}
    block.update(ultrasonic)
    return {"sensor_type": "ultrasonic", "ultrasonic": block, "mount_height_mm": 400.0,
            "samples": 3, "max_spread_mm": 5, "min_range_mm": 20.0}


def test_ultrasonic_temperature_compensated_distance():
    assert speed_of_sound_m_s(20.0) == pytest.approx(343.42)
    module, state = fake_lgpio(echo_us=1000.0)
    sensor = UltrasonicSensor(water_cfg(), temp_c=20.0, lgpio_module=module, sleep=lambda s: None)
    assert sensor.read_distance_mm() == pytest.approx(171.71, abs=1e-6)
    assert ("out", 5) in state["calls"] and ("alert", 6) in state["calls"]
    assert ("trigger", 5, 10, 1) in state["calls"]
    assert echo_to_mm(1000.0, 30.0) == pytest.approx((331.3 + 0.606 * 30) / 2, abs=1e-9)
    result = measure(sensor, {"water_level": water_cfg()})
    assert result["temp_c_used"] == 20.0 and result["valid"] is True
    assert result["level_mm"] == pytest.approx(400.0 - 171.71, abs=1e-6)


def test_ultrasonic_echo_timeout_gives_an_invalid_reading_with_a_reason():
    module, _ = fake_lgpio(echo_us=None)
    sensor = UltrasonicSensor(water_cfg(), temp_c=20.0, lgpio_module=module, sleep=lambda s: None)
    with pytest.raises(ReadingError, match="echo_timeout"):
        sensor.read_distance_mm()
    result = measure(sensor, {"water_level": water_cfg()})
    assert result["valid"] is False and result["reason"] == "echo_timeout"
    assert result["readings"] == [None, None, None] and result["distance_mm"] is None
    with pytest.raises(ConfigError, match="water_level.ultrasonic.echo_timeout_ms"):
        UltrasonicSensor(water_cfg(echo_timeout_ms=None), temp_c=20.0, lgpio_module=module).read_distance_mm()


# -- AHT20 ---------------------------------------------------------------------------------


def aht_bytes(status: int, rh_raw: int, t_raw: int) -> list[int]:
    data = [status, rh_raw >> 12, (rh_raw >> 4) & 0xFF, ((rh_raw & 0x0F) << 4) | (t_raw >> 16),
            (t_raw >> 8) & 0xFF, t_raw & 0xFF]
    return data + [aht20_crc8(bytes(data))]


class FakeBus:
    def __init__(self, frames, status=0x18):
        self.frames, self.status, self.writes = list(frames), status, []

    def read_byte(self, address):
        return self.status

    def write_i2c_block_data(self, address, register, data):
        self.writes.append([register, *data])

    def read_bytes(self, address, count):
        return self.frames.pop(0)

    def close(self):
        pass


def test_aht20_crc_and_known_vector():
    assert aht20_crc8(bytes([0xBE, 0xEF])) == 0x92  # Sensirion CRC-8 example
    raw = bytes(aht_bytes(0x1C, 0x80000, 0x66666))
    assert raw[1:6] == bytes([0x80, 0x00, 0x06, 0x66, 0x66])
    temp, rh = aht20_convert(raw)
    assert rh == pytest.approx(50.0, abs=1e-3) and temp == pytest.approx(30.0, abs=1e-3)
    bus = FakeBus([aht_bytes(0x1C, 0x80000, 0x66666)], status=0x10)  # not calibrated
    sensor = Aht20(3, "0x38", sleep=lambda s: None, bus_factory=lambda n: bus)
    assert sensor.address == 0x38
    assert sensor.read() == pytest.approx((30.0, 50.0), abs=1e-3)
    assert bus.writes == [[0xBE, 0x08, 0x00], [0xAC, 0x33, 0x00]]


def test_aht20_busy_retries_once_then_read_ok_0():
    good = aht_bytes(0x1C, 0x80000, 0x66666)
    busy = aht_bytes(0x9C, 0x80000, 0x66666)
    waits = []
    retried = Aht20(1, "0x38", sleep=waits.append, bus_factory=lambda n: FakeBus([busy, good]))
    assert retried.measure()["read_ok"] == 1 and waits == [0.08, 0.08]
    failed = Aht20(1, "0x38", sleep=lambda s: None, bus_factory=lambda n: FakeBus([busy, busy]))
    assert failed.measure() == {"temp_c": None, "rh_pct": None, "read_ok": 0, "reason": "busy"}
    bad_crc = good[:6] + [good[6] ^ 0xFF]
    with pytest.raises(SensorReadError, match="crc"):
        Aht20(1, "0x38", sleep=lambda s: None, bus_factory=lambda n: FakeBus([bad_crc])).read()
