# auth — Kakao login for homefarm.D

Self-contained FastAPI router. Spec, console checklist and decisions: `docs/30_kakao_login.md` (Korean).

## Mount (after the app is copied into D, D9)

```python
from auth import router as auth_router; app.include_router(auth_router)
```
`homefarm.D/` must be on `sys.path`. `auth.current_user(request)` returns the logged-in `users` row or `None`.

## Environment (required; never put in a file)

| Variable | Meaning |
|---|---|
| `KAKAO_REST_API_KEY` | Kakao app REST API key (client_id) |
| `KAKAO_CLIENT_SECRET` | Kakao client secret |
| `KAKAO_REDIRECT_URI` | exactly as registered, e.g. `http://localhost:8457/auth/kakao/callback` |
| `HOMEFARM_SESSION_SECRET` | long random string: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `FARM_DB` (optional) | SQLite path; default `C:/homefarm_data/homefarm_d.db` (D6) |

Missing any required one: `/auth/*` answer "카카오 로그인 설정이 없어요"; nothing else is affected.

## Contract

| Item | Value |
|---|---|
| Routes | `GET /auth/login`, `GET /auth/kakao/login`, `GET /auth/kakao/callback`, `POST /auth/logout`, `GET /auth/me` |
| `/auth/me` output | `{logged_in: bool, user_id: int\|null, nickname: str\|null, configured: bool[, message]}` |
| Session cookie | `hf_session`, HMAC-SHA256 signed `{uid, exp, kind}`, HttpOnly, SameSite=Lax, Secure on https, 30 days (proposal) |
| State cookie | `hf_oauth_state`, path `/auth/kakao`, 600 s, deleted after callback |
| Table | `users(user_id, provider, provider_user_id, nickname, created_at, last_login_at)`, `UNIQUE(provider, provider_user_id)` |
| Kakao tokens | used once in memory, never stored or logged |
| Logs | `login ok user_id=N`; failures log step + HTTP status only; uvicorn access log has `code`/`state` masked |
| Settings | `auth_config.json` (no secrets) |
| Dependencies | FastAPI/Starlette + standard library only (`urllib.request`, `hmac`, `sqlite3`) |

## Tests

```
C:\Users\sho36\.venvs\homefarm_c\Scripts\python.exe -m pytest auth/tests -q
```
Kakao is mocked; no network. Pass criterion: all pass.
