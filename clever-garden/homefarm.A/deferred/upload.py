"""Send captures to the analysis host.

Purpose: send capture JSON + photos to the analysis host.
Input: outbox.
Output: sent / kept.
On failure: stays in data/outbox/, retried; oldest kept.
"""

from pathlib import Path


def upload_outbox(config: dict, outbox_dir: Path) -> int:
    """Try to send everything in the outbox; return how many captures were sent."""
    raise NotImplementedError("TODO: send to config `upload.endpoint`")
