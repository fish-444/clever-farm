"""Moved to homefarm.C/phone_analysis/measure/roboflow_workflow.py (R1 WP1, 2026-12-08). This name stays for old imports."""
import sys

import _c_path  # noqa: F401
from phone_analysis.measure import roboflow_workflow as _moved

sys.modules[__name__] = _moved
