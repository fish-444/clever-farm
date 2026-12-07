"""Signed cookie values (HMAC-SHA256, standard library only).

Format: base64url(json payload) + "." + base64url(hmac). The payload always has
"exp" (unix seconds) and "kind" so a state cookie can never be used as a session.
"""
import base64
import hashlib
import hmac
import json
import time
from typing import Optional


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _mac(secret: str, msg: bytes) -> bytes:
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).digest()


def sign(secret: str, kind: str, data: dict, max_age_s: int, now: Optional[float] = None) -> str:
    payload = dict(data, kind=kind, exp=int((now or time.time()) + max_age_s))
    body = _b64e(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return body + "." + _b64e(_mac(secret, body.encode("ascii")))


def verify(secret: str, kind: str, value: Optional[str], now: Optional[float] = None) -> Optional[dict]:
    """Payload if the signature, kind and expiry are good; else None."""
    if not secret or not value or value.count(".") != 1:
        return None
    body, sig = value.split(".")
    try:
        good = hmac.compare_digest(_b64d(sig), _mac(secret, body.encode("ascii")))
        if not good:
            return None
        payload = json.loads(_b64d(body))
    except (ValueError, UnicodeError):
        return None
    if not isinstance(payload, dict) or payload.get("kind") != kind:
        return None
    if int(payload.get("exp", 0)) < (now or time.time()):
        return None
    return payload
