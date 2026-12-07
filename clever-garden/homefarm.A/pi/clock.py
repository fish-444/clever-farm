"""Wall clock and NTP sync state. No RTC on this Pi (DS3231 on hold, D33).

Purpose: one place for the timestamp written in every log row and its `clock_synced` flag.
Encoding (the only one in the repo, 2026-11-22): `clock_synced` is the integer 1 (synced) or 0
(not synced / unknown), in every CSV and JSON (sensor, water_level, motion, scan manifest,
hw_check, main).
Input: none. On the Pi it reads `timedatectl show -p NTPSynchronized --value`.
Output: `iso_now()` -> ISO 8601 with offset; `clock_synced()` -> 1 or 0.
On the PC (not Linux) the clock counts as synced (1): Windows keeps it with its own time service.
On failure: Linux without `timedatectl` (container) or any error -> 0; never raises.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from datetime import datetime

SYNC_COMMAND = ["timedatectl", "show", "-p", "NTPSynchronized", "--value"]


def iso_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def parse_ntp_synchronized(text: str | None) -> int:
    """`timedatectl show -p NTPSynchronized --value` prints `yes` or `no`; anything else -> 0."""
    return 1 if (text or "").strip().lower() == "yes" else 0


def clock_synced(run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
                 platform: str = sys.platform) -> int:
    """1 when the clock is NTP-synchronised (always 1 on the PC), else 0. Never raises."""
    if not platform.startswith("linux"):
        return 1
    try:
        done = run(SYNC_COMMAND, capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return 0
    if done.returncode != 0:
        return 0
    return parse_ntp_synchronized(done.stdout)
