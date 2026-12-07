"""Receive results from the analysis host.

Purpose: receive results JSON from the analysis host.
Input: results.
Output: data/results/
On failure: missing -> "no analysis" status.
"""

from pathlib import Path


def latest_result(results_dir: Path) -> dict | None:
    """Return the newest results JSON, or None when there is no analysis yet."""
    raise NotImplementedError("TODO: open; the PC never writes to the Pi (docs/decisions.md D3)")
