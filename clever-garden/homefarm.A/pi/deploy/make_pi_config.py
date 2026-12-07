"""Create or update the Pi's own config/config.json. Run by setup.sh on the Pi; safe to run again.

New file: a copy of config.example.json with the Pi's values: `runtime.mode = "pi"`,
`scan.root` and `calibration.session_root` under the Pi data folder, no SSH key path (the key
lives on the PC only).
Existing file: only the keys it lacks are added (owner values are never changed).
Standard library only (it runs before the venv has jsonschema; setup.sh validates afterwards).
Prints one JSON line.

Use: python3 pi/deploy/make_pi_config.py --app /home/gusdn/homefarm/app --data /home/gusdn/homefarm/data
"""

import argparse
import json
import sys
from pathlib import Path

PI_VALUES = {("runtime", "mode"): "pi", ("transfer", "ssh_key_path"): None}


def merge_missing(config: dict, defaults: dict, prefix: str = "") -> list[str]:
    """Same rule as pi.config_loader.merge_missing (copied: no jsonschema needed here)."""
    added = []
    for key, value in defaults.items():
        if key not in config:
            config[key] = json.loads(json.dumps(value))
            added.append(prefix + key)
        elif isinstance(config[key], dict) and isinstance(value, dict):
            added += merge_missing(config[key], value, f"{prefix}{key}.")
    return added


def make(app: Path, data: Path) -> dict:
    example = json.loads((app / "config" / "config.example.json").read_text(encoding="utf-8"))
    target = app / "config" / "config.json"
    if target.exists():
        config = json.loads(target.read_text(encoding="utf-8"))
        added = merge_missing(config, example)
        created = False
    else:
        config = example
        for (block, key), value in PI_VALUES.items():
            config[block][key] = value
        config["scan"]["root"] = (data / "scans").as_posix()
        # calibration sessions made on the Pi (rail sweep, flat-field, colour) are pulled to the PC
        config["calibration"]["session_root"] = (data / "calib" / "sessions").as_posix()
        config["_note"] = "Pi config, made by pi/deploy/make_pi_config.py from config.example.json"
        added, created = [], True
    if created or added:
        target.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return {"tool": "make_pi_config", "config": target.as_posix(), "created": created, "added": added,
            "runtime_mode": config["runtime"]["mode"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        out = make(args.app, args.data)
    except (OSError, json.JSONDecodeError, KeyError) as exc:
        print(json.dumps({"tool": "make_pi_config", "error": str(exc)}))
        return 4
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
