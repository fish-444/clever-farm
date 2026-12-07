"""Model registry.

Purpose: load the models listed in config `models`; check the file hash.
Input: config, models folder.
Output: enabled models by name, with their versions.
On failure: file missing or hash mismatch -> that step gets status `skipped_no_model`.
"""

from pathlib import Path


def load_models(config: dict, models_dir: Path) -> dict:
    """Return {id: model entry} for enabled models whose file and sha256 check out."""
    raise NotImplementedError("TODO: check files and hashes of enabled models")
