"""R1 WP1 proof of no change: the same photos give the same values through
(1) the old C route before the move (fixtures/measure_golden_before.json, recorded 2026-12-08 before the move),
(2) the old C route now, (3) the D route POST /v1/measure.

Real v14 weights run (about 2 minutes). Each route runs in its own process (the old app and the D server must not
share one import space). Skipped when the photos (homefarm.C/data/phone) or the registered weights are missing.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import measure_parity  # noqa: E402

GOLDEN = HERE / "fixtures" / "measure_golden_before.json"


def _ready() -> str:
    missing = [p for p in measure_parity.PHOTOS if not (measure_parity.C_ROOT / "data" / "phone" / p).is_file()]
    if missing:
        return f"photos missing: {missing[:2]}"
    try:
        sys.path.append(str(measure_parity.C_ROOT))
        from phone_analysis.providers.yolo_box import registry_entry, weights_of
        for name in ("canopy_detector_v14", "leaf_box_detector_v14"):
            weights_of(registry_entry(name))
    except Exception as exc:  # weights or registry not on this machine
        return f"weights not ready: {exc}"
    return ""


@pytest.mark.skipif(bool(_ready()), reason=_ready() or "ready")
@pytest.mark.parametrize("route", ["old", "d"])
def test_same_values_as_before_the_move(route):
    out = Path(tempfile.mkdtemp()) / f"{route}.json"
    run = subprocess.run([sys.executable, "-I", "-X", "utf8", str(HERE / "measure_parity.py"), route, str(out)],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    assert run.returncode == 0, run.stderr[-2000:]
    before = json.loads(GOLDEN.read_text(encoding="utf-8"))
    now = json.loads(out.read_text(encoding="utf-8"))
    assert sorted(now) == sorted(before)
    for photo in before:
        assert now[photo] == before[photo], photo
