"""Hardware check for the step-1 wiring; the owner runs it on the Pi (D31-D36).

Use: python -m pi.hw_check <pins|relay|servo|rail|ultrasonic|aht|all> [--sim] [options]
Prints ONE line of JSON; details go to logs/hw_check_<date>.log. Never writes config.

  pins                       the GPIO pin check of pi/config_loader.py only
  relay [--answer h|l]       drives IN1 (GPIO17) 2 s, then releases it, and asks whether the LEDs
                             followed. With led.relay.active_low null it probes the raw level:
                             HIGH for 2 s, then LOW for 2 s; answer "h" (LEDs on while HIGH ->
                             active_low false) or "l" (on while LOW -> active_low true).
  servo --bar led1|led3 --pulse-us N [--wide] [--release]
                             one raw pulse; 1000-2000 us (RC-servo convention), 500-2500 with --wide
  servo --bar .. --sweep     min -> max -> home through the mapping; refused while it is null
  rail --jog +|- --seconds S [--duty D]
                             S <= 2, D <= motion.dc.max_duty. "+"/"-" follow motion.home_end; while
                             it is null, "+" drives A-IA and "-" drives A-IB (reported as pin_driven)
  rail --measure-speed --dir +|- --seconds S [--distance-mm D]
                             drives S seconds; the owner measures the distance with a ruler; one
                             candidate row in logs/rail_speed_candidates.csv (config untouched)
  ultrasonic [--n N]         N readings: median, spread, temperature used
  aht                        both AHT20 once
  all                        pins, aht, ultrasonic, and whether the PWM chip exists (nothing moves)
--sim uses fake devices (no GPIO, no I2C), for a dry run on the PC.
Park the bridge by hand before a servo check: this tool does not know where the bridge is.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import time
from datetime import date
from pathlib import Path

from pi.clock import clock_synced, iso_now
from pi.config_loader import ConfigError, load_config, require
from pi.hw.pins import gpio_uses, pin_errors

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "config.json"
LOG_DIR = ROOT / "logs"
SPEED_FILE = "rail_speed_candidates.csv"
SPEED_COLUMNS = ["timestamp", "clock_synced", "direction", "pin_driven", "duty", "seconds",
                 "distance_mm", "speed_mm_s"]
RELAY_ON_S = 2.0
MAX_JOG_S = 2.0
PULSE_US = (1000, 2000)  # standard RC-servo range
PULSE_US_WIDE = (500, 2500)  # extended RC-servo range


class CheckError(RuntimeError):
    """A check refused to run; the message says why."""


class Logger:
    def __init__(self, log_dir: Path) -> None:
        self.path = Path(log_dir) / f"hw_check_{date.today().isoformat()}.log"

    def __call__(self, text: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(f"{iso_now()} {text}\n")


def ask(prompt: str, answer: str | None) -> str:
    return answer if answer is not None else input(prompt).strip().lower()


# -- fakes for --sim -----------------------------------------------------------------------

class FakeOutput:
    def __init__(self, pin, active_high=True, initial_value=None):
        self.pin, self.value = pin, 0

    def on(self):
        self.value = 1

    def off(self):
        self.value = 0

    def close(self):
        pass


class FakeMotor:
    def __init__(self, forward, backward, pwm=True):
        self.calls = []

    def forward(self, speed):
        self.calls.append(("a", speed))

    def backward(self, speed):
        self.calls.append(("b", speed))

    def stop(self):
        self.calls.append(("stop", 0))


class FakeAht:
    def __init__(self, sensor_id):
        self.sensor_id = sensor_id

    def measure(self):
        return {"temp_c": None, "rh_pct": None, "read_ok": 0, "reason": "sim: no I2C"}


# -- checks --------------------------------------------------------------------------------

def check_pins(config, args, log) -> dict:
    errors = pin_errors(config)
    log(f"pins: {gpio_uses(config)} errors={errors}")
    return {"ok": not errors, "pins": gpio_uses(config), "errors": errors}


def check_relay(config, args, log) -> dict:
    relay = config["led"].get("relay") or {}
    require(config, ["led.relay.in1_gpio"])
    sleep = (lambda s: None) if args.sim else time.sleep
    if args.sim:
        factory = FakeOutput
    else:
        from gpiozero import OutputDevice as factory
    pin = int(relay["in1_gpio"])
    if relay.get("active_low") is None:
        device = factory(pin, active_high=True, initial_value=False)
        try:
            log(f"relay probe: GPIO{pin} HIGH {RELAY_ON_S} s")
            device.on()
            sleep(RELAY_ON_S)
            log(f"relay probe: GPIO{pin} LOW {RELAY_ON_S} s")
            device.off()
            sleep(RELAY_ON_S)
        finally:
            device.close()
        answer = ask("LEDs on while HIGH (h) or while LOW (l)? ", args.answer)
        if answer not in ("h", "l"):
            return {"ok": False, "mode": "probe", "answer": answer,
                    "hint": "answer h or l; if the relay never clicks, see the JD-VCC note in docs/wiring.md"}
        suggestion = answer == "l"
        log(f"relay probe answer {answer} -> active_low {suggestion}")
        return {"ok": True, "mode": "probe", "answer": answer,
                "suggest": {"led.relay.active_low": suggestion},
                "next": "write the suggested value into config by hand, then run hw_check relay again"}
    from pi.hw.real import RelayLamp

    lamp = RelayLamp(relay, device_factory=factory)
    try:
        lamp.set(True)
        log(f"relay: on {RELAY_ON_S} s (active_low {relay['active_low']})")
        sleep(RELAY_ON_S)
        lamp.set(False)
        log("relay: off")
    finally:
        lamp.close()
    answer = ask("Did the LEDs go on for 2 s and then off? (y/n) ", args.answer)
    return {"ok": answer == "y", "mode": "lamp", "answer": answer,
            "hint": "" if answer == "y" else "flip led.relay.active_low, or check the JD-VCC jumper (docs/wiring.md)"}


def _servo(config, args):
    from pi.hw.led_tilt import ServoTiltDriver

    root = Path(args.sysfs_root) if args.sysfs_root else None
    kwargs = {"sysfs_root": root} if root else {}
    return ServoTiltDriver(config["led_tilt"], **kwargs)


def check_servo(config, args, log) -> dict:
    if args.bar not in ("led1", "led3"):
        raise CheckError("--bar led1 or --bar led3 is required")
    if args.sim and not args.sysfs_root:
        raise CheckError("--sim needs --sysfs-root <folder with a fake pwmchip> for the servo")
    driver = _servo(config, args)
    warning = "park the bridge by hand first; this tool does not check the bridge position"
    if args.sweep:
        lo, hi = driver.limits()  # ConfigError while null
        require(config, ["led_tilt.home_deg"])
        for deg in (lo, hi, float(config["led_tilt"]["home_deg"])):
            driver.set_angle(args.bar, deg)
            log(f"servo sweep {args.bar} -> {deg} deg ({driver.pulse_us(args.bar, deg):.0f} us)")
        return {"ok": True, "bar": args.bar, "swept_deg": [lo, hi, config["led_tilt"]["home_deg"]],
                "warning": warning}
    if args.release:
        driver.release(args.bar)
        log(f"servo release {args.bar}")
        return {"ok": True, "bar": args.bar, "released": True}
    if args.pulse_us is None:
        raise CheckError("give --pulse-us N, --sweep or --release")
    low, high = PULSE_US_WIDE if args.wide else PULSE_US
    if not low <= args.pulse_us <= high:
        raise CheckError(f"--pulse-us {args.pulse_us} outside {low}-{high} us"
                         + ("" if args.wide else " (use --wide for 500-2500 us)"))
    duty = driver.write_pulse(args.bar, args.pulse_us)
    log(f"servo {args.bar} pulse {args.pulse_us} us duty_cycle {duty} ns chip {driver.chip()}")
    return {"ok": True, "bar": args.bar, "pulse_us": args.pulse_us, "duty_cycle_ns": duty,
            "chip": str(driver.chip()), "held": True, "warning": warning,
            "next": "note the bar angle for this pulse; find the pulses for the safe min/max angle"}


def _rail(config, args):
    from pi.hw.dc_rail import DcRailDriver

    kwargs = {"motor_factory": FakeMotor, "sleep": lambda s: None} if args.sim else {}
    return DcRailDriver(config["motion"], log_path=ROOT / config["motion"].get("log_file", "data/logs/motion.csv"),
                        **kwargs)


def _jog_pin(driver, direction: str) -> str:
    if driver.cfg.get("home_end") is None:
        return "a" if direction == "+" else "b"
    return driver.pin_for(direction)


def check_rail(config, args, log) -> dict:
    if args.dir not in ("+", "-"):
        raise CheckError("give --jog + / --jog - (or --dir with --measure-speed)")
    if args.seconds is None or not 0 < args.seconds <= MAX_JOG_S:
        raise CheckError(f"--seconds must be > 0 and <= {MAX_JOG_S}")
    driver = _rail(config, args)
    duty = args.duty if args.duty is not None else config["motion"]["dc"].get("duty")
    if duty is None:
        raise CheckError("give --duty D (motion.dc.duty is null)")
    if duty > driver.max_duty:
        raise CheckError(f"--duty {duty} above motion.dc.max_duty {driver.max_duty}")
    pin = _jog_pin(driver, args.dir)
    elapsed = driver.drive(pin, duty, args.seconds, direction=f"jog{args.dir}")
    log(f"rail jog {args.dir} pin {pin} duty {duty} {elapsed:.3f} s")
    out = {"ok": True, "direction": args.dir, "pin_driven": f"in_{pin}", "duty": duty,
           "seconds": round(elapsed, 3), "home_end_known": config["motion"].get("home_end") is not None}
    if not args.measure_speed:
        out["next"] = ("set motion.home_end to the pin that moves the bridge toward the home end "
                       "(\"a\" or \"b\")")
        return out
    text = args.distance_mm if args.distance_mm is not None else ask("distance moved (mm, ruler): ", None)
    distance = float(text)
    speed = distance / args.seconds
    path = LOG_DIR / SPEED_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        if is_new:
            writer.writerow(SPEED_COLUMNS)
        writer.writerow([iso_now(), clock_synced(), args.dir, f"in_{pin}", duty, args.seconds,
                         distance, round(speed, 4)])
    log(f"rail speed candidate {args.dir}: {distance} mm / {args.seconds} s = {speed:.3f} mm/s")
    out.update(distance_mm=distance, speed_mm_s=round(speed, 4), candidates_file=str(path),
               next="repeat a few times per direction; enter the median into motion.dc.speed_mm_s by hand")
    return out


def _read_aht(config, args) -> dict:
    out = {}
    for sensor_id in ("aht_upper", "aht_lower"):
        if args.sim:
            sensor = FakeAht(sensor_id)
        else:
            from pi.hw.real import Aht20

            cfg = config["sensors"][sensor_id]
            sensor = Aht20(cfg["bus"], cfg["address"])
        out[sensor_id] = sensor.measure()
    return out


def check_aht(config, args, log) -> dict:
    got = _read_aht(config, args)
    log(f"aht: {got}")
    return {"ok": all(r["read_ok"] for r in got.values()), **got}


def check_ultrasonic(config, args, log) -> dict:
    from pi.hw.water_level import ReadingError, UltrasonicSensor

    source = config["water_level"]["ultrasonic"]["temp_source"]
    temp = _read_aht(config, args)[source]["temp_c"]
    if args.sim:
        from pi.hw.water_level import SimWaterLevelSensor

        sensor = SimWaterLevelSensor(level_mm=0, mount_height_mm=0, readings=[None] * args.n)
    else:
        sensor = UltrasonicSensor(config["water_level"], temp_c=temp)
    readings, reasons = [], []
    for _ in range(args.n):
        try:
            readings.append(round(sensor.read_distance_mm(), 2))
        except ReadingError as exc:
            readings.append(None)
            reasons.append(str(exc))
    good = [r for r in readings if r is not None]
    log(f"ultrasonic: temp {temp} readings {readings}")
    return {"ok": bool(good) and not reasons, "n": args.n, "temp_c_used": temp,
            "median_mm": statistics.median(good) if good else None,
            "spread_mm": (max(good) - min(good)) if good else None,
            "failed": len(reasons), "reasons": sorted(set(reasons)), "readings_mm": readings}


def check_all(config, args, log) -> dict:
    out = {"pins": check_pins(config, args, log), "aht": check_aht(config, args, log)}
    try:
        out["ultrasonic"] = check_ultrasonic(config, args, log)
    except ConfigError as exc:
        out["ultrasonic"] = {"ok": False, "error": str(exc)}
    if not args.sim or args.sysfs_root:
        try:
            out["pwm_chip"] = {"ok": True, "chip": str(_servo(config, args).chip())}
        except RuntimeError as exc:
            out["pwm_chip"] = {"ok": False, "error": str(exc)}
    out["ok"] = all(v.get("ok") for v in out.values())
    return out


CHECKS = {"pins": check_pins, "relay": check_relay, "servo": check_servo, "rail": check_rail,
          "ultrasonic": check_ultrasonic, "aht": check_aht, "all": check_all}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pi.hw_check", description="Step-1 hardware check (one JSON line).")
    p.add_argument("check", choices=sorted(CHECKS))
    p.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    p.add_argument("--sim", action="store_true")
    p.add_argument("--answer", help="relay: non-interactive answer")
    p.add_argument("--bar")
    p.add_argument("--pulse-us", type=float)
    p.add_argument("--wide", action="store_true")
    p.add_argument("--sweep", action="store_true")
    p.add_argument("--release", action="store_true")
    p.add_argument("--sysfs-root", help="servo: PWM sysfs root (default /sys/class/pwm)")
    p.add_argument("--jog", dest="dir", choices=["+", "-"])
    p.add_argument("--dir", dest="dir", choices=["+", "-"])
    p.add_argument("--seconds", type=float)
    p.add_argument("--duty", type=float)
    p.add_argument("--measure-speed", action="store_true")
    p.add_argument("--distance-mm", type=float)
    p.add_argument("--n", type=int, default=7)
    return p


def main(argv: list[str] | None = None, log_dir: Path | None = None) -> int:
    args = parser().parse_args(argv)
    log = Logger(log_dir or LOG_DIR)
    result: dict = {"check": args.check, "sim": args.sim}
    code = 0
    try:
        config = load_config(args.config) if args.check != "pins" else _load_raw(args.config)
        log(f"start {args.check} sim={args.sim}")
        result.update(CHECKS[args.check](config, args, log))
        code = 0 if result.get("ok") else 1
    except (ConfigError, CheckError, ValueError, RuntimeError, OSError, ImportError) as exc:
        result.update(ok=False, error=f"{type(exc).__name__}: {exc}")
        code = 4 if isinstance(exc, (ConfigError, CheckError)) else 1
    log(f"result {json.dumps(result, ensure_ascii=False)}")
    print(json.dumps(result, ensure_ascii=False))
    return code


def _load_raw(path: Path) -> dict:
    """`pins` must report pin errors even though load_config would refuse the config for them."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"cannot read config {path}: {exc}") from exc


if __name__ == "__main__":
    raise SystemExit(main())
