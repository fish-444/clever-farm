"""Switch the lamp on a fixed schedule (D32).

Purpose: when `led.control = "relay"`, set the CFR-02 relay (IN1 = GPIO17, all three LED bars,
on/off only) from the fixed on/off table `led.schedule`; runs every minute from cron and at boot.
Only this module (through pi/hw `make_lamp`) switches the lamp in normal operation.
`led.control = "builtin_timer"`: the lamp has its own timer; nothing is switched.
Input: config.
Output: relay state, one JSON log line on stdout.
On failure: ConfigError naming the null key (`led.schedule.on` / `off`, `led.relay.active_low`);
error -> alert; never retried by an agent.

Use: python3 -m pi.led_switch [--config config/config.json]
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, time
from pathlib import Path

from pi.config_loader import ConfigError, load_config, require
from pi.hw.base import LampSwitch
from pi.hw.motion import make_lamp

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "config.json"


def _hhmm(value: str, key: str) -> time:
    try:
        return datetime.strptime(value, "%H:%M").time()
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{key} must be HH:MM, got {value!r}") from exc


def lamp_should_be_on(config: dict, now: datetime) -> bool:
    """True inside [on, off); a window across midnight (on later than off) wraps."""
    require(config, ["led.schedule.on", "led.schedule.off"])
    on = _hhmm(config["led"]["schedule"]["on"], "led.schedule.on")
    off = _hhmm(config["led"]["schedule"]["off"], "led.schedule.off")
    t = now.time()
    if on == off:
        raise ConfigError("led.schedule.on equals led.schedule.off; the lamp state is undefined")
    return on <= t < off if on < off else (t >= on or t < off)


def apply_schedule(config: dict, now: datetime, lamp: LampSwitch | None = None) -> bool:
    """Set the lamp to what `led.schedule` says for `now`; return the state set."""
    state = lamp_should_be_on(config, now)
    (lamp or make_lamp(config)).set(state)
    return state


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pi.led_switch", description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args(argv)
    now = datetime.now().astimezone()
    try:
        config = load_config(args.config)
        if config["led"]["control"] != "relay":
            print(json.dumps({"tool": "led_switch", "skipped": "led.control is not relay"}))
            return 0
        state = apply_schedule(config, now)
    except ConfigError as exc:
        print(json.dumps({"tool": "led_switch", "error": str(exc)}, ensure_ascii=False))
        return 4
    print(json.dumps({"tool": "led_switch", "time": now.isoformat(timespec="seconds"), "lamp_on": state}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
