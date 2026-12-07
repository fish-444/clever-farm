"""Kakao REST calls (HTTPS only), via urllib.request.

`http_request` is the single network function; tests replace it.
Errors never carry response bodies, codes or tokens: only the HTTP status.
"""
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional, Tuple


class KakaoError(Exception):
    """Safe to log: message holds only a step name and an HTTP status."""


def http_request(method: str, url: str, headers: dict, body: Optional[bytes],
                 timeout_s: float) -> Tuple[int, bytes]:
    if not url.startswith("https://"):
        raise KakaoError("refused non-https Kakao url")
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, b""
    except (urllib.error.URLError, OSError) as e:
        raise KakaoError(f"network error ({type(e).__name__})") from None


def authorize_url(cfg: dict, client_id: str, redirect_uri: str, state: str) -> str:
    q = urllib.parse.urlencode({"response_type": "code", "client_id": client_id,
                                "redirect_uri": redirect_uri, "state": state})
    return f"{cfg['kakao_authorize_url']}?{q}"


def exchange_code(cfg: dict, client_id: str, client_secret: str,
                  redirect_uri: str, code: str) -> str:
    """Authorization code -> access token (kept in memory only, never stored)."""
    body = urllib.parse.urlencode({"grant_type": "authorization_code", "client_id": client_id,
                                   "redirect_uri": redirect_uri, "code": code,
                                   "client_secret": client_secret}).encode("utf-8")
    status, raw = http_request("POST", cfg["kakao_token_url"],
                               {"Content-Type": "application/x-www-form-urlencoded;charset=utf-8"},
                               body, cfg["http_timeout_s"])
    if status != 200:
        raise KakaoError(f"token exchange failed (http {status})")
    try:
        token = json.loads(raw).get("access_token")
    except ValueError:
        token = None
    if not token:
        raise KakaoError("token exchange: no access_token")
    return token


def fetch_user(cfg: dict, access_token: str) -> Tuple[str, str]:
    """-> (kakao user id as text, nickname or "")."""
    status, raw = http_request("GET", cfg["kakao_user_url"],
                               {"Authorization": f"Bearer {access_token}",
                                "Content-Type": "application/x-www-form-urlencoded;charset=utf-8"},
                               None, cfg["http_timeout_s"])
    if status != 200:
        raise KakaoError(f"user info failed (http {status})")
    try:
        me = json.loads(raw)
    except ValueError:
        raise KakaoError("user info: bad json") from None
    uid = me.get("id")
    if uid is None:
        raise KakaoError("user info: no id")
    profile = (me.get("kakao_account") or {}).get("profile") or {}
    nickname = profile.get("nickname") or (me.get("properties") or {}).get("nickname") or ""
    return str(uid), str(nickname)
