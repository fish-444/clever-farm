"""Analysis entry point, the same command on every host.

    python -m homefarm_analysis.run --capture <capture.json> --images <dir> \
        --config <config.json> --out <results.json>

Input: capture JSON, image folder, config.
Output: results JSON (numbers only), see docs/data_formats.md.
On failure: steps are independent; each records its own status.
Stub: every step is written as "not_implemented".
"""

import argparse
import hashlib
import json
import socket
from pathlib import Path

STEPS = ("depth", "height", "grade", "color", "detect", "segment")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("capture", "images", "config", "out"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args(argv)

    config_bytes = args.config.read_bytes()
    results = {
        "capture_ref": args.capture.name,
        "host": socket.gethostname(),
        "calib_id": json.loads(config_bytes)["calibration"]["current_id"],
        "model_versions": {},
        "config_hash": hashlib.sha256(config_bytes).hexdigest(),
        "steps": {step: {"status": "not_implemented"} for step in STEPS},
    }
    args.out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
