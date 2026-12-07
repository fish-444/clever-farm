"""Pick the motion driver and the lamp switch from config, lay out rail positions, park.

Purpose: one place that turns the config into a `MotionDriver` (one rail axis, x only; D18)
and a `LampSwitch` (`make_lamp`).
Input: config. Output: `SimDriver` ("sim") or `DcRailDriver` ("dc_timed", D34);
`RelayLamp` (`led.control = "relay"`, D32) or `FakeLampSwitch` (`runtime.mode = "pc_sim"`).
On failure: ConfigError naming every key that is still null, or an unknown driver / control.
"""

import time
from collections.abc import Callable

from pi.config_loader import ConfigError, require
from pi.hw.base import LampSwitch, MotionDriver

TRAVEL_KEYS = ["motion.x_travel_mm"]
PARK_KEYS = ["motion.park_x_mm"]


def make_driver(config: dict, sleep: Callable[[float], None] = time.sleep) -> MotionDriver:
    require(config, ["motion.driver", *TRAVEL_KEYS])
    motion = config["motion"]
    if motion["driver"] == "sim":
        from pi.hw.fake import SimDriver

        return SimDriver(motion["x_travel_mm"], motion["settle_s"], sleep)
    if motion["driver"] == "dc_timed":
        from pi.hw.dc_rail import DcRailDriver

        return DcRailDriver(motion, sleep)
    raise ConfigError(f"motion.driver {motion['driver']!r} has no driver; use 'sim' or 'dc_timed'")


def make_lamp(config: dict) -> LampSwitch:
    """The lamp switch for `led.control`; a fake one when `runtime.mode` is "pc_sim"."""
    require(config, ["led.control"])
    control = config["led"]["control"]
    if control != "relay":
        raise ConfigError(f"led.control is {control!r}: the lamp has its own timer, nothing to switch")
    if config.get("runtime", {}).get("mode") == "pc_sim":
        from pi.hw.fake import FakeLampSwitch

        return FakeLampSwitch()
    require(config, ["led.relay.in1_gpio", "led.relay.active_low"])
    from pi.hw.real import RelayLamp

    return RelayLamp(config["led"]["relay"])


def rail_grid(config: dict) -> list[float]:
    """Positions every `rail_calibration.step_mm` from 0, plus the far end of the travel."""
    require(config, TRAVEL_KEYS)
    travel, step = config["motion"]["x_travel_mm"], config["rail_calibration"]["step_mm"]
    count = int(travel // step)
    xs = [round(k * step, 6) for k in range(count + 1)]
    if travel - xs[-1] > 1e-6:
        xs.append(float(travel))
    return xs


def rail_visits(config: dict) -> list[dict]:
    """Visiting order for the rail calibration: `pos_idx`, `cmd_x_mm`, `direction`, `approach_x_mm`.

    `direction` "+" = the position is reached moving toward +x (from `approach_x_mm` below it),
    "-" = moving toward -x. With `rail_calibration.both_directions` every position is visited
    on an ascending pass and again on a descending pass, so backlash shows as a difference.
    At a travel end the approach start is clamped to the travel.
    """
    xs = rail_grid(config)
    rail = config["rail_calibration"]
    travel = config["motion"]["x_travel_mm"]
    visits = [{"pos_idx": i, "cmd_x_mm": x, "direction": "+",
               "approach_x_mm": max(0.0, x - rail["approach_mm"])} for i, x in enumerate(xs)]
    if rail["both_directions"]:
        visits += [{"pos_idx": i, "cmd_x_mm": x, "direction": "-",
                    "approach_x_mm": min(float(travel), x + rail["approach_mm"])}
                   for i, x in reversed(list(enumerate(xs)))]
    return visits


def park(driver: MotionDriver, config: dict) -> float:
    """Move the bridge to `motion.park_x_mm` (D25). Returns the park position."""
    require(config, PARK_KEYS)
    x_mm = float(config["motion"]["park_x_mm"])
    driver.move_to(x_mm)
    return x_mm
