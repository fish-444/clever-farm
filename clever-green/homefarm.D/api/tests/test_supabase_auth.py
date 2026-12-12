"""Tests for api/supabase_auth.py. Supabase is replaced by a fake, except the optional live test at the end.

Run from homefarm.D:  python -m pytest api/tests -q
Live test (needs the two throw-away users and TEST_PASSWORD in the environment): it is skipped otherwise.
"""

import logging
import os
import sys
from pathlib import Path

import pytest
import requests
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from api.supabase_auth import (  # noqa: E402
    MSG_AUTH_UNREACHABLE,
    MSG_LOGIN_REQUIRED,
    AuthSettings,
    add_cors,
    bearer_token,
    make_require_user,
)

SETTINGS = AuthSettings(
    supabase_url="https://example.supabase.co",
    publishable_key="sb_publishable_test",
    allowed_origins=["http://localhost:3000"],
)
USER = "11111111-1111-1111-1111-111111111111"


class FakeResponse:
    def __init__(self, status_code, body=None):
        self.status_code = status_code
        self._body = body

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class FakeSupabase:
    """Answers like GET /auth/v1/user: token "good" belongs to USER, everything else is rejected."""

    def __init__(self):
        self.calls = []
        self.mode = "normal"

    def __call__(self, url, headers=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "timeout": timeout})
        if self.mode == "down":
            raise requests.ConnectionError("unreachable")
        if self.mode == "error":
            return FakeResponse(500, {})
        if self.mode == "not_json":
            return FakeResponse(200, None)
        if self.mode == "list":
            return FakeResponse(200, [USER])
        if headers["Authorization"] == "Bearer h.good.s":
            return FakeResponse(200, {"id": USER, "aud": "authenticated"})
        return FakeResponse(401, {"msg": "invalid JWT"})


def build(fake, settings=SETTINGS, clock=None):
    app = FastAPI()
    add_cors(app, settings)
    kwargs = {"http_get": fake}
    if clock is not None:
        kwargs["clock"] = clock
    require_user = make_require_user(settings, **kwargs)

    @app.get("/v1/whoami")
    def whoami(user_id: str = Depends(require_user)):
        return {"user_id": user_id}

    return TestClient(app)


def test_bearer_token_parsing():
    assert bearer_token("Bearer abc") == "abc"
    assert bearer_token("bearer abc") == "abc"
    assert bearer_token("Basic abc") is None
    assert bearer_token("Bearer ") is None
    assert bearer_token("abc") is None
    assert bearer_token(None) is None


def test_no_token_is_401_and_supabase_is_not_asked():
    fake = FakeSupabase()
    r = build(fake).get("/v1/whoami")
    assert r.status_code == 401 and r.json()["detail"] == MSG_LOGIN_REQUIRED
    assert fake.calls == []


def test_good_token_returns_the_user_id_and_sends_the_right_request():
    fake = FakeSupabase()
    r = build(fake).get("/v1/whoami", headers={"Authorization": "Bearer h.good.s"})
    assert r.status_code == 200 and r.json() == {"user_id": USER}
    call = fake.calls[0]
    assert call["url"] == "https://example.supabase.co/auth/v1/user"
    assert call["headers"]["apikey"] == "sb_publishable_test"
    assert call["timeout"] == SETTINGS.timeout_seconds


def test_token_that_is_not_a_jwt_is_401_without_asking_supabase():
    fake = FakeSupabase()
    for junk in ("good", "a.b", "a.b.c.d", "h." + "x" * 9000 + ".s"):
        r = build(fake).get("/v1/whoami", headers={"Authorization": f"Bearer {junk}"})
        assert r.status_code == 401, junk
    assert fake.calls == []


def test_answer_that_is_not_an_object_is_401():
    fake = FakeSupabase()
    fake.mode = "list"
    assert build(fake).get("/v1/whoami", headers={"Authorization": "Bearer h.good.s"}).status_code == 401


def test_rejected_token_is_401():
    r = build(FakeSupabase()).get("/v1/whoami", headers={"Authorization": "Bearer h.forged.s"})
    assert r.status_code == 401 and r.json()["detail"] == MSG_LOGIN_REQUIRED


def test_supabase_down_is_503_not_401():
    fake = FakeSupabase()
    fake.mode = "down"
    r = build(fake).get("/v1/whoami", headers={"Authorization": "Bearer h.good.s"})
    assert r.status_code == 503 and r.json()["detail"] == MSG_AUTH_UNREACHABLE


def test_supabase_5xx_is_503():
    fake = FakeSupabase()
    fake.mode = "error"
    r = build(fake).get("/v1/whoami", headers={"Authorization": "Bearer h.good.s"})
    assert r.status_code == 503


def test_answer_without_a_user_id_is_401():
    fake = FakeSupabase()
    fake.mode = "not_json"
    r = build(fake).get("/v1/whoami", headers={"Authorization": "Bearer h.good.s"})
    assert r.status_code == 401


def test_missing_settings_is_503():
    fake = FakeSupabase()
    r = build(fake, AuthSettings(supabase_url="", publishable_key="")).get(
        "/v1/whoami", headers={"Authorization": "Bearer h.good.s"}
    )
    assert r.status_code == 503 and fake.calls == []


def test_accepted_token_is_cached_then_asked_again_after_expiry():
    fake = FakeSupabase()
    now = [1000.0]
    client = build(fake, clock=lambda: now[0])
    headers = {"Authorization": "Bearer h.good.s"}
    assert client.get("/v1/whoami", headers=headers).status_code == 200
    assert client.get("/v1/whoami", headers=headers).status_code == 200
    assert len(fake.calls) == 1
    now[0] += SETTINGS.cache_seconds + 1
    assert client.get("/v1/whoami", headers=headers).status_code == 200
    assert len(fake.calls) == 2


def test_rejected_token_is_never_cached():
    fake = FakeSupabase()
    client = build(fake)
    headers = {"Authorization": "Bearer h.forged.s"}
    client.get("/v1/whoami", headers=headers)
    client.get("/v1/whoami", headers=headers)
    assert len(fake.calls) == 2


def test_one_users_cache_entry_is_not_used_for_another_token():
    fake = FakeSupabase()
    client = build(fake)
    assert client.get("/v1/whoami", headers={"Authorization": "Bearer h.good.s"}).status_code == 200
    assert client.get("/v1/whoami", headers={"Authorization": "Bearer good2"}).status_code == 401


def test_token_does_not_appear_in_logs(caplog):
    fake = FakeSupabase()
    with caplog.at_level(logging.DEBUG):
        client = build(fake)
        client.get("/v1/whoami", headers={"Authorization": "Bearer h.good.s"})
        client.get("/v1/whoami", headers={"Authorization": "Bearer forged-secret-token"})
    assert "forged-secret-token" not in caplog.text
    assert "Bearer h.good.s" not in caplog.text


def test_cors_allows_only_the_configured_origin():
    client = build(FakeSupabase())
    ok = client.options(
        "/v1/whoami",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET",
                 "Access-Control-Request-Headers": "authorization"},
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    other = client.options(
        "/v1/whoami",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET",
                 "Access-Control-Request-Headers": "authorization"},
    )
    assert "access-control-allow-origin" not in other.headers


def test_settings_from_env():
    s = AuthSettings.from_env({"SUPABASE_URL": "https://x.supabase.co/", "SUPABASE_PUBLISHABLE_KEY": "k",
                               "CG_ALLOWED_ORIGINS": "http://localhost:3000, https://a.example ,"})
    assert s.supabase_url == "https://x.supabase.co" and s.configured
    assert s.allowed_origins == ["http://localhost:3000", "https://a.example"]
    assert not AuthSettings.from_env({}).configured


@pytest.mark.skipif(
    not (os.environ.get("TEST_PASSWORD") and os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_PUBLISHABLE_KEY")),
    reason="live check: needs SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY and TEST_PASSWORD",
)
def test_live_real_supabase_token():
    settings = AuthSettings.from_env()
    signed_in = requests.post(
        f"{settings.supabase_url}/auth/v1/token?grant_type=password",
        headers={"apikey": settings.publishable_key},
        json={"email": "rls-test-a@clever-green.invalid", "password": os.environ["TEST_PASSWORD"]},
        timeout=10,
    )
    assert signed_in.status_code == 200
    body = signed_in.json()

    app = FastAPI()
    require_user = make_require_user(settings)

    @app.get("/v1/whoami")
    def whoami(user_id: str = Depends(require_user)):
        return {"user_id": user_id}

    client = TestClient(app)
    good = client.get("/v1/whoami", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert good.status_code == 200 and good.json()["user_id"] == body["user"]["id"]
    tampered = body["access_token"][:-4] + ("AAAA" if not body["access_token"].endswith("AAAA") else "BBBB")
    assert client.get("/v1/whoami", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401
    assert client.get("/v1/whoami").status_code == 401
