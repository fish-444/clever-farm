"""Put homefarm.C on sys.path so the shared measure code (phone_analysis.measure) imports. HOMEFARM_C_ROOT overrides."""
import os
import sys

ROOT = os.environ.get("HOMEFARM_C_ROOT") or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
if ROOT not in sys.path:
    sys.path.append(ROOT)
