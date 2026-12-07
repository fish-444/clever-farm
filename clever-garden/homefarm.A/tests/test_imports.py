import importlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MODULES = sorted(
    ".".join(path.relative_to(ROOT).with_suffix("").parts)
    for package in ("pi", "homefarm_analysis", "pc", "calib", "scan", "phone")
    for path in (ROOT / package).rglob("*.py")
    if path.name != "__init__.py"
)
HARDWARE_LIBS = ("smbus2", "gpiozero", "RPi", "lgpio")


@pytest.mark.parametrize("module", MODULES)
def test_module_imports_without_hardware_libs(module):
    importlib.import_module(module)
    assert not [lib for lib in HARDWARE_LIBS if lib in sys.modules]


def test_all_modules_found():
    assert len(MODULES) == 76  # +pi.clock, pi.hw_check, pi.hw.pins, pi.hw.dc_rail (11-21); pi.deploy.* x2 (11-22); calib.next, run, auto_capture, photometric, color (prompt 05)


def test_run_stub_writes_not_implemented(tmp_path):
    from homefarm_analysis.run import STEPS, main

    out = tmp_path / "results.json"
    fixtures = ROOT / "tests" / "fixtures"
    code = main([
        "--capture", str(fixtures / "capture_example.json"),
        "--images", str(fixtures / "images"),
        "--config", str(ROOT / "config" / "config.example.json"),
        "--out", str(out),
    ])
    results = json.loads(out.read_text(encoding="utf-8"))
    assert code == 0
    assert set(results["steps"]) == set(STEPS)
    assert all(step["status"] == "not_implemented" for step in results["steps"].values())
