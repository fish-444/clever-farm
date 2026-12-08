"""Moved to homefarm.C/phone_analysis/measure/leafcolor/color.py (R1 WP1, 2026-12-08). This name stays for old imports."""
import sys

import _c_path  # noqa: F401
from phone_analysis.measure.leafcolor import color as _moved

sys.modules[__name__] = _moved
