"""One full run, started by cron.

Purpose: order: capture -> led_check -> sensor -> alert; `--sensor-only` runs the sensor step only.
The Pi sends nothing: the PC pulls photos over SSH (pc/pull_photos.py).
Hardware by config `runtime.mode`: "pi" -> pi.hw.real, "pc_sim" -> no hardware (read_ok 0 rows).
Capture: with `clock.require_sync_for_capture` and the clock not NTP-synced (no RTC, D33) the
step is skipped with reason `clock_not_synced`; on "pc_sim" it is skipped (no cameras). Otherwise
`pi.capture.capture_all` takes cam01 then cam02 into data/images and writes the capture JSON to
data/captures (prompt 06 turns this into the daily beta scan). led_check is still a TODO.
Input: config.
Output: one JSON summary line on stdout, also appended to data/logs/main.jsonl.
On failure: each step wrapped; one failure does not stop the rest; exit code 1 if a step failed.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from pathlib import Path

from pi.clock import clock_synced, iso_now
from pi.config_loader import ConfigError, load_config

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "config.json"
NO_CAMERAS = "pc_sim: no cameras"


def step_capture(config: dict, synced: int, data_root: Path, cameras=None) -> dict:
    if config["clock"]["require_sync_for_capture"] and not synced:
        return {"status": "skipped", "reason": "clock_not_synced"}
    if cameras is None and config["runtime"]["mode"] != "pi":
        return {"status": "skipped", "reason": NO_CAMERAS}
    from pi.capture import capture_all, write_capture_json

    result = capture_all(config, data_root / "images", cameras)
    capture_json = write_capture_json(config, result, data_root / "captures", lambda: synced)
    status = "ok" if not result["missing"] else ("partial" if result["images"] else "error")
    return {"status": status, "images": [i["file"] for i in result["images"]],
            "flags": result["flags"], "errors": result["errors"], "capture_json": capture_json.name}


def step_sensor(config: dict, data_root: Path) -> dict:
    from pi.sensor import read_sensors

    rows = read_sensors(config, data_root / "logs" / "sensor.csv",
                        water_log_path=data_root / "logs" / Path(config["water_level"]["log_file"]).name)
    return {"status": "ok", "read_ok": {r["sensor_id"]: int(r["read_ok"]) for r in rows}}


def run(config: dict, sensor_only: bool, data_root: Path,
        synced: Callable[[], int] = clock_synced, clock: Callable[[], str] = iso_now,
        cameras=None) -> dict:
    sync = synced()
    summary = {"tool": "main", "timestamp": clock(), "clock_synced": sync,
               "mode": "sensor_only" if sensor_only else "full", "steps": {}}
    steps: list[tuple[str, Callable[[], dict]]] = [("sensor", lambda: step_sensor(config, data_root))]
    if not sensor_only:
        steps = [
            ("capture", lambda: step_capture(config, sync, data_root, cameras)),
            ("led_check", lambda: {"status": "skipped", "reason": "no photo from this run"}),
            *steps,
            ("alert", lambda: {"status": "skipped", "reason": "pi/alert.py not implemented"}),
        ]
    for name, fn in steps:
        try:
            summary["steps"][name] = fn()
        except Exception as exc:  # noqa: BLE001 -- each step wrapped (module docstring)
            summary["steps"][name] = {"status": "error", "reason": f"{type(exc).__name__}: {exc}"}
    return summary


def main(argv: list[str] | None = None, data_root: Path | None = None) -> int:
    """Run the steps in order and return a process exit code."""
    parser = argparse.ArgumentParser(prog="pi.main", description="One full run (cron).")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--sensor-only", action="store_true")
    args = parser.parse_args(argv)
    data_root = data_root or ROOT / "data"
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(json.dumps({"tool": "main", "error": str(exc)}, ensure_ascii=False))
        return 4
    summary = run(config, args.sensor_only, data_root)
    line = json.dumps(summary, ensure_ascii=False)
    print(line)
    log = data_root / "logs" / "main.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8", newline="\n") as f:
        f.write(line + "\n")
    return 1 if any(s["status"] == "error" for s in summary["steps"].values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
