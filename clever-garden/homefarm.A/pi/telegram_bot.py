"""Telegram bot.

Purpose: alerts out. (Questions and approve/reject buttons went away with the LLM agent, D1.)
Input: alert queue.
Output: Telegram messages.
On failure: down -> alerts queue.
"""


def send_alert(text: str) -> None:
    """Send one alert to the owner, or leave it in the queue if Telegram is down."""
    raise NotImplementedError("TODO: send with python-telegram-bot (import inside)")


def run() -> None:
    """Run the bot loop: send queued alerts."""
    raise NotImplementedError("TODO: bot loop")
