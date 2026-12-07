# CLI PROMPT — homefarm D: Kakao login (auth module + login screen) (2026-12-03)

**Work in:** `C:\Users\sho36\OneDrive\작업물저장소\홈팜\homefarm.D`
**Read first:** `docs/decisions.md` (D1–D29), `docs/10_design.md`, `docs/20_ui_spec.md`, `mockup/` (read), and in `homefarm.C/alocasiafarm/alocasia-farm/` (read-only): `main.py` (how the app is created, routers, `StaticFiles`, settings / env vars, `state` table), `requirements.txt`.
**Language:** code/comments English; docs and report Korean.
Add **D30** to `docs/decisions.md`: "Kakao login is built now as a separate module in D; it is wired into the app after the app is copied into D (D9). Overrides the timing in D18 for login only; the community stays '준비 중'."

---

## 0. Why this shape

The app has **not** been copied into D yet (D9: after C's current phase is reported done). So build login as a **self-contained FastAPI router** in `homefarm.D/auth/` that can be mounted into the app later with **one `include_router` line**, and test it on its own now. **Do not edit any file in `homefarm.C`.**

---

## 1. Owner does this in the Kakao Developers console (write it as a checklist in `docs/30_kakao_login.md`, Korean, with where each item is in the console)

1. Create an app in Kakao Developers.
2. Turn on **카카오 로그인 (활성화)**.
3. Register **Redirect URIs** under [앱] > [플랫폼 키] > [REST API 키] > [카카오 로그인 리다이렉트 URI]:
   - `http://localhost:<port>/auth/kakao/callback` (laptop test)
   - `http://<laptop Wi-Fi IP>:<port>/auth/kakao/callback` (phone test on home Wi-Fi, D23) — note in the doc that the owner must check whether the console accepts a private IP; if not, phone testing waits for a domain.
3-1. **Platform info** (from Kakao's REST API "시작하기 > 준비"): enter the site under [앱] > [플랫폼 키] and [앱] > [제품 링크 관리] (the laptop URL now; the real domain at deployment).
3-2. **호출 허용 IP 주소 (optional, security):** Kakao can accept API calls only from registered IPs. At home the laptop's public IP changes, so recommend leaving it off for development and turning it on at deployment with the server's fixed IP; write this as a choice for the owner.
3-3. Kakao API calls are **HTTPS only** — our server always calls `https://kauth.kakao.com` / `https://kapi.kakao.com`; our own page may stay http on the laptop for testing.
4. **동의항목:** nickname (프로필 닉네임) only. Do not request email, phone, gender, birthday.
5. **Client secret:** turn on, use it.
6. Set in the terminal before starting (never in a file): `KAKAO_REST_API_KEY`, `KAKAO_CLIENT_SECRET`, `KAKAO_REDIRECT_URI`, `HOMEFARM_SESSION_SECRET` (a long random string; give the owner a one-line command to generate it).

---

## 2. Build (`homefarm.D/auth/`)

Use only FastAPI/Starlette and the standard library plus `httpx` if the app's venv already has it (check `requirements.txt`; if not, use `urllib.request` — **no new packages without asking**).

### Endpoints (router prefix `/auth`)
| Method | Path | Does |
|---|---|---|
| GET | `/auth/kakao/login` | create a random `state`, keep it in a short-lived signed cookie, redirect 302 to `https://kauth.kakao.com/oauth/authorize?response_type=code&client_id=…&redirect_uri=…&state=…` |
| GET | `/auth/kakao/callback` | check `state` (reject on mismatch); on `error=access_denied` → back to the login screen with "로그인이 취소됐어요"; else POST the `code` to `https://kauth.kakao.com/oauth/token` (with client secret), GET `https://kapi.kakao.com/v2/user/me`, take the Kakao **id** and nickname, find-or-create the user, set our session cookie, redirect to `/` |
| POST | `/auth/logout` | clear our session cookie (and call Kakao logout for the token if one is stored; optional, say which) |
| GET | `/auth/me` | `{logged_in, user_id, nickname}` for the screen |

### Session
- Our own signed session cookie (`HttpOnly`, `SameSite=Lax`, `Secure` only when served over https), signed with `HOMEFARM_SESSION_SECRET`. Lifetime: 30 days, propose and label "제안".
- Do **not** store Kakao access/refresh tokens unless a feature needs them; if stored, say where and why.

### Users table (SQLite, the D DB from D6, path from the same setting)
`users(user_id INTEGER PK, provider TEXT, provider_user_id TEXT, nickname TEXT, created_at, last_login_at, UNIQUE(provider, provider_user_id))`. Nothing else about the person.
Add the table to the backup/CSV export design (D10) in the spec; do not export secrets.

### Linking existing records (design only — the app is not in D yet)
In `docs/30_kakao_login.md`: how greenhouses/plants/records get an owner `user_id` after the copy (recommend: every existing row goes to the first user who logs in, once, with a confirm screen), and which endpoints must then check "this record belongs to the logged-in user". List the app's endpoints that would need that check (from `main.py`, read-only). No code for this now.

### Safety rules
- Keys and secrets only from environment variables; if one is missing the routes return a clear Korean message ("카카오 로그인 설정이 없어요") and the rest of the app still works.
- Never log the code, tokens, secret or the full Kakao response; log only "login ok user_id=N".
- `state` check is mandatory (CSRF).
- Redirect only to paths inside our app after login (no open redirect via a `next` parameter).

---

## 3. Login screen (mockup)

Add to `mockup/`: a login screen (S-login) with the app name, one **카카오 로그인** button and a short line on what is used ("닉네임만 사용해요"), shown when not logged in; and in S4 설정: "로그인: {닉네임}" + **로그아웃**. Use a plain yellow button with the text "카카오 로그인"; **do not copy Kakao's logo image** — note in the spec that the final button must follow Kakao's official design guide and assets.

---

## 4. Tests (`homefarm.D/auth/tests/`)

With Kakao **mocked** (no real network calls): login redirect contains client_id/redirect_uri/state; callback with wrong state → rejected; callback `access_denied` → login screen; good callback → user created once, second login → same user, `last_login_at` updated; `/auth/me` before/after login; logout clears the cookie; missing env vars → Korean message, no crash; no secret/token appears in log output (scan the captured logs).
Run them with the app's venv Python if it exists (`.venvs/homefarm_c`), else report how to run.

---

## 5. Stop and report (Korean, short)

1. 만든 파일 목록 (`homefarm.D` 안만, C는 안 건드렸다는 확인).
2. 테스트 결과.
3. 사용자가 콘솔에서 할 일 (§1 체크리스트 요약) + 환경 변수 설정 명령.
4. 앱을 D로 옮긴 뒤 붙이는 방법 (한 줄: 어느 파일에 `include_router`), 그리고 기록 소유자 연결 계획 요약.
5. 결정이 필요한 것 (세션 기간, 토큰 저장 여부, 사설 IP 리다이렉트가 안 될 때).
6. 한계, 한 줄씩.

Then stop and wait.
