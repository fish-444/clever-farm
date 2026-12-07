"""Apply an approved proposal to the config.

Purpose: applies a proposal ONLY after the owner approves in Telegram; whitelist check
(`agent.allowed_proposals`); backup.
Input: proposal + approval.
Output: new config.json
On failure: not on whitelist -> reject.
"""

from pathlib import Path


def apply_proposal(proposal: dict, approval: dict, config_path: Path) -> dict:
    """Back up the config, apply the approved change and return the new config."""
    raise NotImplementedError("TODO: whitelist check, backup, write config")
