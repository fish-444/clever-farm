"""Plant height per zone. Heights are estimates, never validated absolute values.

Purpose: rail plane from the rail marker EVERY capture; plant pixels (min height and
green, from config); top percent per zone; overlap zone only -> `height_cm_estimate`;
single-camera zones -> `relative` only.
Input: depth result, config.
Output: heights per zone.
On failure: status `failed`, or skipped when a camera is missing.
Needs a model: no.
"""


def estimate_heights(depth: dict, config: dict) -> dict:
    """Return {"status", "zones": {zone: {"height_cm_estimate" or "relative"}}}."""
    raise NotImplementedError("TODO: rail plane, plant pixels, top percent per zone")
