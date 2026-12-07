"""LLM backend adapter.

Purpose: backend adapter: antigravity_sdk -> gemini_http -> ollama -> rules
(order from config `agent.backend_order`).
Input: prompt.
Output: text.
On failure: falls to the next backend; `rules` always works.
"""


def ask(prompt: str, config: dict) -> str:
    """Send the prompt to the first backend that works and return its reply."""
    raise NotImplementedError("TODO: backends; import their libraries inside functions")
