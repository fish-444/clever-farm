"""Moved to homefarm.C/phone_analysis/measure/colour_post.py (R1 WP1, 2026-12-08). This name stays for old imports."""
import sys

import _c_path  # noqa: F401
from phone_analysis.measure import colour_post as _moved

sys.modules[__name__] = _moved
