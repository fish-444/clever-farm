"""LLM agent. Read-only: never writes config, never touches GPIO, lamps or .env.bot.

Purpose: daily summary, anomaly interpretation, Q&A, config proposals.
Input: numbers only (data/logs, data/results).
Output: messages, data/proposals/*.json
On failure: crash -> nothing else affected.
"""

from pathlib import Path


def daily_summary(config: dict, data_dir: Path) -> str:
    """Summarise the day's numbers as text for the owner."""
    raise NotImplementedError("TODO: summarise logs and results through pi.llm_client")


def propose(config: dict, key_path: str, new: object, reason: str, proposals_dir: Path) -> Path:
    """Write one proposal JSON (label "interpretation") and return its path."""
    raise NotImplementedError("TODO: write a proposal file; never write config")
