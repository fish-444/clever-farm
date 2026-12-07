"""Check from a photo whether the lamp is on.

Purpose: brightness of gray card / frame in photo -> lamp on/off.
Input: photo.
Output: `led_on`, `brightness`.
On failure: gray card not found -> use frame mean, flag.
"""

from pathlib import Path


def check_led(image_path: Path, config: dict) -> dict:
    """Return {"led_on": bool, "brightness": float, "flags": [...]}."""
    raise NotImplementedError("TODO: measure gray card brightness")
