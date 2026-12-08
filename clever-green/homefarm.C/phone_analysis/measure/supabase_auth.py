"""Supabase login check for CLEVER-GREEN calls into this app (decision D79 in homefarm.D/docs/decisions.md).

shortcut: copy of homefarm.D/api/supabase_auth.py (bearer_token, make_require_user) until C and D are one
program (D77); merge then. Same contract: no token or a token Supabase rejects -> 401 "로그인이 필요해요";
Supabase unreachable / not configured -> 503. Tokens are never logged or stored (the cache keeps a SHA-256).

Settings (names only, not secret): SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, FARM_ALLOWED_ORIGINS (comma list).
"""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

import requests
from fastapi import HTTPException

MSG_LOGIN_REQUIRED = "로그인이 필요해요"
MSG_AUTH_UNREACHABLE = "로그인 확인 서버에 연결할 수 없어요"
DEFAULT_ORIGINS = "http://localhost:3000"


@dataclass
class AuthSettings:
    supabase_url: str
    publishable_key: str
    allowed_origins: List[str] = field(default_factory=list)
    cache_seconds: float = 60.0
    timeout_seconds: float = 5.0

    @classmethod
    def from_env(cls, env: Optional[Dict[str, str]] = None) -> "AuthSettings":
        env = os.environ if env is None else env
        origins = env.get("FARM_ALLOWED_ORIGINS", DEFAULT_ORIGINS)
        return cls(supabase_url=env.get("SUPABASE_URL", "").rstrip("/"),
                   publishable_key=env.get("SUPABASE_PUBLISHABLE_KEY", ""),
                   allowed_origins=[o.strip() for o in origins.split(",") if o.strip()])

    @property
    def configured(self) -> bool:
        return self.supabase_url.startswith("https://") and bool(self.publishable_key)


def bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        return None
    return parts[1].strip()


def make_require_user(settings: AuthSettings, http_get: Callable[..., "requests.Response"] = requests.get,
                      clock: Callable[[], float] = time.monotonic):
    """authorization header value -> user id (str), or HTTPException."""
    cache: Dict[str, Tuple[str, float]] = {}

    def require_user(authorization: Optional[str]) -> str:
        token = bearer_token(authorization)
        if token is None:
            raise HTTPException(status_code=401, detail=MSG_LOGIN_REQUIRED)
        if not settings.configured:
            raise HTTPException(status_code=503, detail=MSG_AUTH_UNREACHABLE)
        key = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = clock()
        hit = cache.get(key)
        if hit is not None and hit[1] > now:
            return hit[0]
        try:
            response = http_get(f"{settings.supabase_url}/auth/v1/user",
                                headers={"apikey": settings.publishable_key, "Authorization": f"Bearer {token}"},
                                timeout=settings.timeout_seconds)
        except requests.RequestException:
            raise HTTPException(status_code=503, detail=MSG_AUTH_UNREACHABLE)
        if response.status_code in (400, 401, 403):
            cache.pop(key, None)
            raise HTTPException(status_code=401, detail=MSG_LOGIN_REQUIRED)
        if response.status_code != 200:
            raise HTTPException(status_code=503, detail=MSG_AUTH_UNREACHABLE)
        try:
            user_id = response.json().get("id")
        except ValueError:
            user_id = None
        if not isinstance(user_id, str) or not user_id:
            raise HTTPException(status_code=401, detail=MSG_LOGIN_REQUIRED)
        for stale in [k for k, (_, until) in cache.items() if until <= now]:
            del cache[stale]
        cache[key] = (user_id, now + settings.cache_seconds)
        return user_id

    return require_user


def add_cors(app, settings: AuthSettings) -> None:
    """Only the listed web origins may call this app from a browser. Same-origin app pages are unaffected."""
    from fastapi.middleware.cors import CORSMiddleware

    app.add_middleware(CORSMiddleware, allow_origins=settings.allowed_origins, allow_methods=["POST"],
                       allow_headers=["authorization", "content-type"], allow_credentials=False)
