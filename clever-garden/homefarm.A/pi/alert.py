"""Raise alerts from fixed rules.

Purpose: threshold rules, lamp mismatch, camera/sensor failures, disk space.
Input: logs, flags.
Output: data/alerts/*.json + Telegram (only when config `alerts.channel` is "telegram").
On failure: Telegram down -> stays in queue.
"""

from pathlib import Path


def check_alerts(config: dict, capture: dict, alerts_dir: Path) -> list[dict]:
    """Apply the alert rules to one capture record; write and return the alerts."""
    raise NotImplementedError("TODO: apply thresholds from config `alerts`")
