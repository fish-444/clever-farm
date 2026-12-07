"""Kakao login module tests. Kakao is mocked: no real network call is made."""
import json
import logging
import os
import sqlite3
import sys
import time
import urllib.parse

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import auth  # noqa: E402
from auth import kakao, logredact, session, settings  # noqa: E402

CFG = settings.load_config()

REST_KEY = "rest-key-AAAA1111"
CLIENT_SECRET = "client-secret-BBBB2222"
REDIRECT = "http://localhost:8457/auth/kakao/callback"
SESSION_SECRET = "session-secret-CCCC3333-long-random"
CODE = "auth-code-DDDD4444"
TOKEN = "access-token-EEEE5555"
KAKAO_ID = 4242424242


class FakeKakao:
    """Stands in for kakao.http_request."""

    def __init__(self):
        self.nickname = "토마토집사"
        self.token_status = 200
        self.calls = []

    def __call__(self, method, url, headers, body, timeout_s):
        self.calls.append((method, url))
        assert url.startswith("https://")
        if url == CFG["kakao_token_url"]:
            form = urllib.parse.parse_qs(body.decode())
            assert form["client_secret"] == [CLIENT_SECRET]
            assert form["code"] == [CODE]
            assert form["redirect_uri"] == [REDIRECT]
            if self.token_status != 200:
                return self.token_status, b'{"error":"invalid_grant"}'
            return 200, json.dumps({"access_token": TOKEN, "refresh_token": "refresh-FFFF"}).encode()
        if url == CFG["kakao_user_url"]:
            assert headers["Authorization"] == f"Bearer {TOKEN}"
            return 200, json.dumps({"id": KAKAO_ID, "kakao_account": {
                "profile": {"nickname": self.nickname}}}).encode()
        raise AssertionError("unexpected url")


@pytest.fixture
def env(monkeypatch, tmp_path):
    db = tmp_path / "d.db"
    monkeypatch.setenv("KAKAO_REST_API_KEY", REST_KEY)
    monkeypatch.setenv("KAKAO_CLIENT_SECRET", CLIENT_SECRET)
    monkeypatch.setenv("KAKAO_REDIRECT_URI", REDIRECT)
    monkeypatch.setenv("HOMEFARM_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("FARM_DB", str(db))
    fake = FakeKakao()
    monkeypatch.setattr(kakao, "http_request", fake)
    return {"db": str(db), "fake": fake}


def make_client():
    app = FastAPI()
    app.include_router(auth.router)

    @app.get("/api/plants")
    def plants():  # stands in for "the rest of the app"
        return {"plants": []}

    return TestClient(app, follow_redirects=False)


def start_login(client):
    r = client.get("/auth/kakao/login")
    assert r.status_code == 302
    q = urllib.parse.parse_qs(urllib.parse.urlparse(r.headers["location"]).query)
    return r, q


def full_login(client):
    _, q = start_login(client)
    return client.get("/auth/kakao/callback", params={"code": CODE, "state": q["state"][0]})


def user_rows(db):
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT user_id, provider, provider_user_id, nickname, created_at, "
                           "last_login_at FROM users").fetchall()
    finally:
        con.close()


# ------------------------------------------------------------------ tests
def test_login_redirect_has_client_id_redirect_uri_state(env):
    c = make_client()
    r, q = start_login(c)
    loc = r.headers["location"]
    assert loc.startswith("https://kauth.kakao.com/oauth/authorize?")
    assert q["client_id"] == [REST_KEY]
    assert q["redirect_uri"] == [REDIRECT]
    assert q["response_type"] == ["code"]
    assert len(q["state"][0]) >= 20
    sc = r.headers["set-cookie"]
    assert "hf_oauth_state=" in sc and "HttpOnly" in sc and "samesite=lax" in sc.lower()
    assert "Secure" not in sc                       # http test server
    assert env["fake"].calls == []                  # no Kakao call yet


def test_state_differs_each_time(env):
    c = make_client()
    assert start_login(c)[1]["state"] != start_login(c)[1]["state"]


def test_callback_wrong_state_rejected(env):
    c = make_client()
    start_login(c)
    r = c.get("/auth/kakao/callback", params={"code": CODE, "state": "forged"})
    assert r.status_code == 400
    assert "hf_session" not in r.headers.get("set-cookie", "")
    assert env["fake"].calls == []
    assert not os.path.exists(env["db"]) or user_rows(env["db"]) == []


def test_callback_without_state_cookie_rejected(env):
    c = make_client()
    _, q = start_login(c)
    c.cookies.clear()
    r = c.get("/auth/kakao/callback", params={"code": CODE, "state": q["state"][0]})
    assert r.status_code == 400 and env["fake"].calls == []


def test_expired_state_cookie_rejected(env):
    stale = session.sign(SESSION_SECRET, "state", {"s": "x" * 32}, 600, now=time.time() - 3600)
    assert session.verify(SESSION_SECRET, "state", stale) is None


def test_state_cookie_cannot_be_used_as_session(env):
    v = session.sign(SESSION_SECRET, "state", {"uid": 1}, 600)
    assert session.verify(SESSION_SECRET, "session", v) is None


def test_access_denied_goes_to_login_screen(env):
    c = make_client()
    _, q = start_login(c)
    r = c.get("/auth/kakao/callback", params={"error": "access_denied", "state": q["state"][0]})
    assert r.status_code == 302
    assert r.headers["location"] == "/auth/login?msg=cancelled"
    page = c.get(r.headers["location"])
    assert "로그인이 취소됐어요" in page.text
    assert env["fake"].calls == []


def test_good_callback_creates_user_once_then_updates_last_login(env, monkeypatch):
    c = make_client()
    r = full_login(c)
    assert r.status_code == 302 and r.headers["location"] == "/"
    sc = r.headers["set-cookie"]
    assert "hf_session=" in sc and "HttpOnly" in sc and f"Max-Age={30 * 86400}" in sc
    rows = user_rows(env["db"])
    assert len(rows) == 1
    uid, provider, puid, nick, created, last1 = rows[0]
    assert (provider, puid, nick) == ("kakao", str(KAKAO_ID), "토마토집사")

    # second login a bit later, nickname changed on Kakao
    from auth import users
    monkeypatch.setattr(users, "_now", lambda: "2099-01-01T00:00:00")
    env["fake"].nickname = "새닉네임"
    c2 = make_client()
    assert full_login(c2).status_code == 302
    rows = user_rows(env["db"])
    assert len(rows) == 1
    assert rows[0][0] == uid and rows[0][4] == created
    assert rows[0][5] == "2099-01-01T00:00:00" and rows[0][3] == "새닉네임"


def test_users_table_has_only_the_agreed_columns(env):
    full_login(make_client())
    con = sqlite3.connect(env["db"])
    cols = [r[1] for r in con.execute("PRAGMA table_info(users)")]
    con.close()
    assert cols == ["user_id", "provider", "provider_user_id", "nickname", "created_at", "last_login_at"]


def test_me_before_and_after_login(env):
    c = make_client()
    assert c.get("/auth/me").json() == {"logged_in": False, "user_id": None, "nickname": None,
                                        "configured": True}
    full_login(c)
    me = c.get("/auth/me").json()
    assert me["logged_in"] is True and me["nickname"] == "토마토집사" and isinstance(me["user_id"], int)


def test_tampered_session_cookie_is_not_logged_in(env):
    c = make_client()
    full_login(c)
    good = c.cookies.get("hf_session")
    body, sig = good.split(".")
    forged = session._b64e(json.dumps({"exp": 9999999999, "kind": "session", "uid": 2}).encode())
    c.cookies.clear()
    c.cookies.set("hf_session", forged + "." + sig)
    assert c.get("/auth/me").json()["logged_in"] is False
    c.cookies.clear()
    c.cookies.set("hf_session", good)                      # control: the real cookie still works
    assert c.get("/auth/me").json()["logged_in"] is True
    c.cookies.clear()
    c.cookies.set("hf_session", body + "." + session._b64e(b"x" * 32))
    assert c.get("/auth/me").json()["logged_in"] is False


def test_logout_clears_cookie(env):
    c = make_client()
    full_login(c)
    r = c.post("/auth/logout")
    assert r.status_code == 200 and r.json()["logged_in"] is False
    sc = r.headers["set-cookie"]
    assert sc.startswith("hf_session=") and ("Max-Age=0" in sc or "expires=" in sc.lower())
    assert c.get("/auth/me").json()["logged_in"] is False


def test_token_exchange_failure_goes_to_login_screen(env):
    env["fake"].token_status = 401
    c = make_client()
    r = full_login(c)
    assert r.headers["location"] == "/auth/login?msg=failed"
    assert "hf_session=" not in r.headers.get("set-cookie", "")


def test_no_open_redirect(env):
    c = make_client()
    _, q = start_login(c)
    r = c.get("/auth/kakao/callback",
              params={"code": CODE, "state": q["state"][0], "next": "https://evil.example"})
    assert r.headers["location"] == "/"
    assert settings.is_local_path("/") and not settings.is_local_path("//evil.example")
    assert not settings.is_local_path("https://evil.example") and not settings.is_local_path("/\\evil")


def test_login_page_message_is_whitelisted(env):
    c = make_client()
    r = c.get("/auth/login", params={"msg": "<script>alert(1)</script>"})
    assert "<script>alert" not in r.text and "카카오 로그인" in r.text and "닉네임만 사용해요" in r.text


@pytest.mark.parametrize("missing", list(settings.REQUIRED_ENV))
def test_missing_env_gives_korean_message_and_app_still_works(env, monkeypatch, missing):
    monkeypatch.delenv(missing)
    c = make_client()
    for path in ("/auth/kakao/login", "/auth/kakao/callback?code=x&state=y"):
        r = c.get(path)
        assert r.status_code == 503 and "카카오 로그인 설정이 없어요" in r.text
    assert "카카오 로그인 설정이 없어요" in c.get("/auth/login").text
    me = c.get("/auth/me").json()
    assert me["logged_in"] is False and me["configured"] is False
    assert me["message"] == "카카오 로그인 설정이 없어요"
    assert c.get("/api/plants").json() == {"plants": []}
    assert env["fake"].calls == []


def test_no_secret_or_token_in_logs(env, caplog):
    caplog.set_level(logging.DEBUG)
    c = make_client()
    full_login(c)                                           # success
    env["fake"].token_status = 400
    full_login(make_client())                               # token failure
    start_login(c)
    c.get("/auth/kakao/callback", params={"code": CODE, "state": "bad"})  # state failure
    # the test client's own request log (httpx) is not server output; skip it
    text = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith("httpx"))
    assert "login ok user_id=1" in text
    for s in (REST_KEY, CLIENT_SECRET, SESSION_SECRET, CODE, TOKEN, "refresh-FFFF",
              str(KAKAO_ID), "invalid_grant", "토마토집사"):
        assert s not in text, s


def test_session_secret_rotation_logs_everyone_out(env, monkeypatch):
    c = make_client()
    full_login(c)
    monkeypatch.setenv("HOMEFARM_SESSION_SECRET", "another-secret")
    assert c.get("/auth/me").json()["logged_in"] is False


def test_access_log_hides_code_and_state():
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "x", 0, '%s - "%s %s HTTP/%s" %d',
                            ("127.0.0.1:5000", "GET",
                             f"/auth/kakao/callback?code={CODE}&state=abc123", "1.1", 302), None)
    lg = logging.getLogger("uvicorn.access")
    assert any(isinstance(f, logredact.RedactOAuthQuery) for f in lg.filters)
    for f in lg.filters:
        f.filter(rec)
    out = rec.getMessage()
    assert CODE not in out and "abc123" not in out
    assert "/auth/kakao/callback?code=***&state=***" in out
