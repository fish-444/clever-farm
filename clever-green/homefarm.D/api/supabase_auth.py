"""Supabase login check for the analysis backend (FastAPI).

The browser sends ``Authorization: Bearer <Supabase access token>``. This module asks the Supabase Auth
server who the token belongs to (``GET <project>/auth/v1/user``) and returns the user id (UUID string).

Contract
--------
- ``make_require_user(settings)`` -> FastAPI dependency returning ``user_id: str``.
- No token, or a token Supabase rejects  -> HTTP 401, ``{"detail": "로그인이 필요해요"}``.
- Supabase cannot be reached / answers 5xx -> HTTP 503, ``{"detail": "로그인 확인 서버에 연결할 수 없어요"}``.
- Settings come from the environment (not secret): ``SUPABASE_URL``, ``SUPABASE_PUBLISHABLE_KEY``,
  ``CG_ALLOWED_ORIGINS`` (comma-separated origins allowed by CORS).
- Tokens are never logged or stored; the cache keeps only a SHA-256 of the token.

shortcut: asks Supabase on a cache miss instead of verifying the JWT signature locally with the project's
public keys (JWKS). That needs one more package (PyJWT with crypto); switch when the request rate makes the
extra round trip matter. See docs/40_clever_green_gap_plan.md section 4-4.
"""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

import requests
from fastapi import Header, HTTPException

MSG_LOGIN_REQUIRED = "로그인이 필요해요"
MSG_AUTH_UNREACHABLE = "로그인 확인 서버에 연결할 수 없어요"


@dataclass
class AuthSettings:
    supabase_url: str
    publishable_key: str
    allowed_origins: List[str] = field(default_factory=list)
    cache_seconds: float = 60.0      # how long an accepted token is trusted without asking again
    timeout_seconds: float = 5.0

    @classmethod
    def from_env(cls, env: Optional[Dict[str, str]] = None) -> "AuthSettings":
        env = os.environ if env is None else env
        origins = [o.strip() for o in env.get("CG_ALLOWED_ORIGINS", "").split(",") if o.strip()]
        return cls(
            supabase_url=env.get("SUPABASE_URL", "").rstrip("/"),
            publishable_key=env.get("SUPABASE_PUBLISHABLE_KEY", ""),
            allowed_origins=origins,
        )

    @property
    def configured(self) -> bool:
        return self.supabase_url.startswith("https://") and bool(self.publishable_key)


def bearer_token(authorization: Optional[str]) -> Optional[str]:
    """``"Bearer abc"`` -> ``"abc"``; anything else -> ``None``."""
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        return None
    return parts[1].strip()


def make_require_user(
    settings: AuthSettings,
    http_get: Callable[..., "requests.Response"] = requests.get,
    clock: Callable[[], float] = time.monotonic,
):
    """Build the dependency. ``http_get`` and ``clock`` are replaceable in tests."""
    cache: Dict[str, Tuple[str, float]] = {}

    def require_user(authorization: Optional[str] = Header(default=None)) -> str:
        token = bearer_token(authorization)
        # not a JWT (header.payload.signature): refused here, without a call to Supabase per junk request
        if token is None or token.count(".") != 2 or len(token) > 8192:
            raise HTTPException(status_code=401, detail=MSG_LOGIN_REQUIRED)
        if not settings.configured:
            raise HTTPException(status_code=503, detail=MSG_AUTH_UNREACHABLE)

        key = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = clock()
        hit = cache.get(key)
        if hit is not None and hit[1] > now:
            return hit[0]

        try:
            response = http_get(
                f"{settings.supabase_url}/auth/v1/user",
                headers={"apikey": settings.publishable_key, "Authorization": f"Bearer {token}"},
                timeout=settings.timeout_seconds,
            )
        except requests.RequestException:
            raise HTTPException(status_code=503, detail=MSG_AUTH_UNREACHABLE)

        if response.status_code in (400, 401, 403):
            cache.pop(key, None)
            raise HTTPException(status_code=401, detail=MSG_LOGIN_REQUIRED)
        if response.status_code != 200:
            raise HTTPException(status_code=503, detail=MSG_AUTH_UNREACHABLE)
        try:
            body = response.json()
        except ValueError:
            body = None
        user_id = body.get("id") if isinstance(body, dict) else None
        if not isinstance(user_id, str) or not user_id:
            raise HTTPException(status_code=401, detail=MSG_LOGIN_REQUIRED)

        # Drop expired entries so the cache cannot grow without bound.
        for stale in [k for k, (_, until) in cache.items() if until <= now]:
            del cache[stale]
        cache[key] = (user_id, now + settings.cache_seconds)
        return user_id

    return require_user


def add_cors(app, settings: AuthSettings) -> None:
    """Allow only the configured frontend origins to call the backend from a browser."""
    from fastapi.middleware.cors import CORSMiddleware

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["authorization", "content-type"],
        allow_credentials=False,
    )
