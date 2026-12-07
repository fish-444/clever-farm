"""Camera settings lock (D26) and the calibration event log.

Geometry settings (`width`, `height`, `fourcc`, `focus`) change the calibration; they must match
`camera_lock.<cam>`. Photometric settings (`exposure`, `white_balance`, `gain`): every change is
logged; once a value is filled in `photometric.<cam>` (D40, which supersedes that part of D26),
a camera reporting a different value is refused like a geometry difference. A null value is
logged only.
`focus` in the lock: "fixed" (no focus ring; nothing to read), "auto_disabled" or
"manual_taped" (both: the camera's autofocus must be off).
Event log: `calib/calib_events.jsonl` (one JSON object per line, append only). `calib.status`
reads it to mark calibrations stale.
"""

import json
from pathlib import Path

from calib.common import REPO_ROOT

GEOMETRY_KEYS = ("width", "height", "fourcc", "focus")
PHOTOMETRIC_KEYS = ("exposure", "white_balance", "gain")
EVENTS_FILE = "calib_events.jsonl"
EVENTS = {
    "geometry_mismatch": "a geometry setting differs from camera_lock",
    "refocus": "owner reports a refocus",
    "knock": "owner reports a knock on a camera or the bridge",
    "mounted": "cameras mounted on the bridge",
    "frame_height_changed": "upper frame height changed",
    "strip_moved": "marker strip moved or reprinted",
    "intrinsics_verify_failed": "calib.verify after mounting: error above the limit",
    "intrinsics_verified": "calib.verify after mounting: error within the limit",
    "scan_alert": "scan median marker reprojection error above scan.alert_px",
    "photometric_change": "exposure, white balance or gain changed (logged)",
    "photometric_mismatch": "a photometric setting differs from a filled photometric.<cam> value (D40)",
    "color_drift_alert": "colour-patch drift above step1.max_color_drift (written by the prompt-07 tools)",
}


def compare(lock: dict, current: dict) -> tuple[list[dict], dict]:
    """(geometry differences, photometric values) of one camera against its lock entry.

    `current`: what the camera reports (`width`, `height`, `fourcc`, `auto_focus`, and any of
    the photometric keys). A geometry key the camera does not report (absent or None) is not
    compared.
    """
    diffs = []
    for key in ("width", "height", "fourcc"):
        if current.get(key) is not None and current[key] != lock[key]:
            diffs.append({"key": key, "locked": lock[key], "current": current[key]})
    if lock["focus"] in ("auto_disabled", "manual_taped") and current.get("auto_focus") is True:
        diffs.append({"key": "focus", "locked": lock["focus"], "current": "autofocus on"})
    photometric = {k: current[k] for k in PHOTOMETRIC_KEYS if k in current}
    return diffs, photometric


def photometric_diffs(fixed: dict | None, current: dict) -> list[dict]:
    """Differences from the filled `photometric.<cam>` values (D40). Null values and values the
    camera does not report are not compared (the same rule as for geometry keys)."""
    diffs = []
    for key in PHOTOMETRIC_KEYS:
        want, got = (fixed or {}).get(key), current.get(key)
        if want is not None and got is not None and float(got) != float(want):
            diffs.append({"key": key, "fixed": want, "current": got})
    return diffs


def geometry(config: dict, cams: list[str]) -> dict:
    """The locked geometry settings of the given cameras, stored in every calibration file."""
    return {cam: {k: config["camera_lock"][cam][k] for k in GEOMETRY_KEYS} for cam in cams}


def events_path(calib_dir: Path | None = None) -> Path:
    return (calib_dir or REPO_ROOT / "calib") / EVENTS_FILE


def add_event(event: str, time: str, calib_dir: Path | None = None, **detail) -> dict:
    if event not in EVENTS:
        raise ValueError(f"unknown event {event}; one of {sorted(EVENTS)}")
    entry = {"time": time, "event": event, **detail}
    path = events_path(calib_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def read_events(calib_dir: Path | None = None) -> list[dict]:
    path = events_path(calib_dir)
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
