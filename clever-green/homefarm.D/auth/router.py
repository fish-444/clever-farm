"""Kakao login router (prefix /auth). Mount with one line: app.include_router(router).

Rules (docs/30_kakao_login.md):
  - secrets only from environment variables; when missing, these routes answer
    "카카오 로그인 설정이 없어요" and the rest of the app is untouched
  - `state` is checked on every callback (CSRF)
  - after login we redirect only to a fixed path inside the app (no `next` parameter)
  - Kakao tokens are used once in memory and never stored or logged
"""
import html
import logging
import secrets as pysecrets
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from . import kakao, logredact, session, settings, users

log = logging.getLogger("homefarm.auth")
logredact.install()  # uvicorn access log would otherwise print ?code=...&state=...

PROVIDER = "kakao"
MSG_NOT_CONFIGURED = "카카오 로그인 설정이 없어요"
# Only these fixed codes can be shown on the login page (no free text from the URL).
LOGIN_MESSAGES = {
    "cancelled": "로그인이 취소됐어요",
    "failed": "로그인하지 못했어요. 잠시 뒤 다시 해 주세요",
    "expired": "로그인 시간이 지났어요. 다시 해 주세요",
    "logged_out": "로그아웃했어요",
}

CFG = settings.load_config()
router = APIRouter(prefix="/auth", tags=["auth"])


# ----------------------------------------------------------------- helpers
def current_user(request: Request) -> Optional[dict]:
    """The logged-in user row, or None. For later ownership checks in the app."""
    payload = session.verify(settings.session_secret(), "session",
                             request.cookies.get(CFG["session_cookie"]))
    if not payload:
        return None
    try:
        return users.get(settings.db_path(CFG), int(payload["uid"]))
    except (KeyError, ValueError, TypeError):
        return None


def _is_https(request: Request) -> bool:
    return request.url.scheme == "https"


def _login_redirect(code: str) -> RedirectResponse:
    return RedirectResponse(f"{CFG['login_page_path']}?msg={code}", status_code=302)


def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    doc = ("<!doctype html><html lang='ko'><head><meta charset='utf-8'>"
           "<meta name='viewport' content='width=device-width, initial-scale=1'>"
           f"<title>{html.escape(title)}</title><style>"
           "body{font-family:system-ui,sans-serif;margin:0;background:#f6f7f4;color:#1f2a24}"
           "main{max-width:420px;margin:0 auto;padding:48px 16px;text-align:center}"
           "h1{font-size:28px;margin:0 0 8px}.muted{color:#5d6b62;font-size:14px}"
           ".note{background:#fff4d6;color:#7a5400;padding:10px 12px;border-radius:10px;margin:16px 0}"
           ".kakao{display:block;width:100%;min-height:48px;border:0;border-radius:12px;background:#FEE500;"
           "color:#191919;font-size:16px;font-weight:600;text-decoration:none;line-height:48px;margin-top:24px}"
           "</style></head><body><main>" + body + "</main></body></html>")
    return HTMLResponse(doc, status_code=status)


def _not_configured() -> HTMLResponse:
    # Variable names are fine to show; values never are.
    return _page(MSG_NOT_CONFIGURED,
                 f"<h1>{html.escape(CFG['app_name'])}</h1><div class='note'>{MSG_NOT_CONFIGURED}</div>"
                 "<div class='muted'>관리자: 환경 변수 4개를 넣고 서버를 다시 켜 주세요 "
                 "(docs/30_kakao_login.md)</div>", status=503)


# ----------------------------------------------------------------- routes
@router.get("/login", response_class=HTMLResponse)
def login_page(msg: str = ""):
    """Minimal S-login. The app's own screen can replace it later (login_page_path)."""
    name = html.escape(CFG["app_name"])
    note = f"<div class='note'>{LOGIN_MESSAGES[msg]}</div>" if msg in LOGIN_MESSAGES else ""
    if not settings.get_secrets():
        return _page(name, f"<h1>{name}</h1>{note}<div class='note'>{MSG_NOT_CONFIGURED}</div>")
    return _page(name, f"<h1>{name}</h1><div class='muted'>식물 기록을 내 계정에 모아 둬요</div>{note}"
                       "<a class='kakao' href='/auth/kakao/login'>카카오 로그인</a>"
                       "<p class='muted'>닉네임만 사용해요</p>")


@router.get("/kakao/login")
def kakao_login(request: Request):
    sec = settings.get_secrets()
    if not sec:
        return _not_configured()
    state = pysecrets.token_urlsafe(24)
    resp = RedirectResponse(kakao.authorize_url(CFG, sec.rest_api_key, sec.redirect_uri, state),
                            status_code=302)
    resp.set_cookie(CFG["state_cookie"],
                    session.sign(sec.session_secret, "state", {"s": state}, CFG["state_max_age_s"]),
                    max_age=CFG["state_max_age_s"], path="/auth/kakao", httponly=True,
                    samesite="lax", secure=_is_https(request))
    return resp


@router.get("/kakao/callback")
def kakao_callback(request: Request, state: str = "", code: str = "", error: str = ""):
    sec = settings.get_secrets()
    if not sec:
        return _not_configured()

    saved = session.verify(sec.session_secret, "state", request.cookies.get(CFG["state_cookie"]))
    if not saved or not state or not pysecrets.compare_digest(str(saved.get("s", "")), state):
        log.warning("login rejected: state mismatch")
        resp = _page("로그인 거부", f"<h1>{html.escape(CFG['app_name'])}</h1>"
                                   f"<div class='note'>{LOGIN_MESSAGES['expired']}</div>"
                                   f"<a class='kakao' href='{CFG['login_page_path']}'>로그인 화면으로</a>",
                     status=400)
        resp.delete_cookie(CFG["state_cookie"], path="/auth/kakao")
        return resp

    if error:
        log.info("login cancelled" if error == "access_denied" else "login failed: kakao returned an error")
        resp = _login_redirect("cancelled" if error == "access_denied" else "failed")
    elif not code:
        log.warning("login failed: no code")
        resp = _login_redirect("failed")
    else:
        try:
            token = kakao.exchange_code(CFG, sec.rest_api_key, sec.client_secret, sec.redirect_uri, code)
            kakao_id, nickname = kakao.fetch_user(CFG, token)
            del token  # not stored anywhere (no feature needs it)
            user_id = users.login(settings.db_path(CFG), PROVIDER, kakao_id, nickname)
        except kakao.KakaoError as e:
            log.warning("login failed: %s", e)
            resp = _login_redirect("failed")
        except Exception as e:  # DB or unexpected; never echo details that could hold a code
            log.error("login failed: %s", type(e).__name__)
            resp = _login_redirect("failed")
        else:
            log.info("login ok user_id=%d", user_id)
            resp = RedirectResponse(CFG["after_login_path"], status_code=302)
            max_age = int(CFG["session_days"]) * 86400
            resp.set_cookie(CFG["session_cookie"],
                            session.sign(sec.session_secret, "session", {"uid": user_id}, max_age),
                            max_age=max_age, path="/", httponly=True, samesite="lax",
                            secure=_is_https(request))
    resp.delete_cookie(CFG["state_cookie"], path="/auth/kakao")
    return resp


@router.post("/logout")
def logout(request: Request):
    """Clears our cookie only. Kakao tokens are not stored, so there is no Kakao logout call."""
    resp = JSONResponse({"logged_in": False, "message": LOGIN_MESSAGES["logged_out"]})
    resp.delete_cookie(CFG["session_cookie"], path="/", httponly=True, samesite="lax",
                       secure=_is_https(request))
    return resp


@router.get("/me")
def me(request: Request):
    u = current_user(request)
    out = {"logged_in": bool(u), "user_id": u["user_id"] if u else None,
           "nickname": u["nickname"] if u else None,
           "configured": settings.get_secrets() is not None}
    if not out["configured"]:
        out["message"] = MSG_NOT_CONFIGURED
    return out
