"""Print the Pi's cron lines from config (so they always match `capture.times` and `sensors.interval_min`).

Standard library only. The owner pastes the output into `crontab -e` (nothing is installed here).
Prints plain cron lines (not JSON: they are meant to be pasted).

Use: python3 pi/deploy/crontab_lines.py --config /home/gusdn/homefarm/app/config/config.json
"""

import argparse
import json
import sys
from pathlib import Path

BASE = "/home/gusdn/homefarm"


def lines(config: dict, base: str = BASE) -> list[str]:
    py = f"{base}/venv/bin/python"
    run = f"cd {base}/app && {py} -m"
    log = f">> {base}/logs/cron.log 2>&1"
    interval = int(config["sensors"]["interval_min"])
    out = [
        f"# homefarm (made by pi/deploy/crontab_lines.py from config; capture.times = {config['capture']['times']})",
        f"# sensors (AHT20 x 2 + water level) every sensors.interval_min = {interval} min",
        f"*/{interval} * * * * {run} pi.main --sensor-only {log}",
        "# capture at each capture.times entry (prompt 06 turns this into the daily beta scan)",
    ]
    for hhmm in config["capture"]["times"]:
        hour, minute = (int(part) for part in hhmm.split(":"))
        out.append(f"{minute} {hour} * * * {run} pi.main {log}")
    out += [
        "# lamp schedule: ONLY when led.control = relay (every minute and at boot)",
        f"* * * * * {run} pi.led_switch {log}",
        f"@reboot {run} pi.led_switch {log}",
        "# old temporary photo job: disable it by putting '#' in front of its line, e.g.",
        "# 0 * * * * /home/gusdn/shoot.sh",
    ]
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args(argv)
    config = json.loads(args.config.read_text(encoding="utf-8"))
    print("\n".join(lines(config)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
