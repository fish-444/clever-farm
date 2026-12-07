# 카카오 로그인 (2026-12-03, D33)

지시서: `prompts/CLI_PROMPT_HOMEFARM_D_KAKAO_LOGIN_AUTH_MODULE_2026-12-03.md`.
코드: `homefarm.D/auth/` (앱과 따로 있는 FastAPI 라우터). 앱이 D 로 오면 (D9) 한 줄로 붙입니다 (§5).
`homefarm.C` 의 파일은 하나도 고치지 않았습니다 (`main.py`·`requirements.txt` 는 읽기만).

---

## 1. 소유자가 카카오 개발자 콘솔에서 할 일 (체크리스트)

메뉴 위치는 지시서에 적힌 이름을 따랐습니다. "(확인 필요)" 는 지시서에 위치가 없어 제가 적은 것이라, 콘솔에서 이름이 조금 다를 수 있습니다.

- [ ] **1. 앱 만들기** — developers.kakao.com → [내 애플리케이션] → [애플리케이션 추가하기]. 앱 이름 예: "홈팜".
- [ ] **2. 카카오 로그인 켜기** — [카카오 로그인] → [일반] (확인 필요) → **사용 설정 ON (활성화)**.
- [ ] **3. 리다이렉트 URI 등록** — [앱] > [플랫폼 키] > [REST API 키] > [카카오 로그인 리다이렉트 URI]
  - `http://localhost:8457/auth/kakao/callback` (노트북 시험. 포트 8457 은 `10_design.md` §1 제안, C 앱 8456 과 겹치지 않게)
  - `http://<노트북 Wi-Fi IP>:8457/auth/kakao/callback` (집 Wi-Fi 에서 폰 시험, D23). IP 는 PowerShell `ipconfig` 의 "무선 LAN … IPv4 주소" (예: `192.168.0.23`).
  - ⚠ **콘솔이 사설 IP(192.168.x.x) 주소를 받아 주는지 소유자가 확인해 주세요.** 안 받으면 폰 시험은 도메인(배포)이 생길 때까지 기다립니다 (§7 결정 3).
  - 공유기가 IP 를 바꾸면 등록한 주소와 달라져 로그인이 실패합니다 → 공유기에서 노트북 IP 고정을 추천.
- [ ] **3-1. 플랫폼(사이트) 정보** — [앱] > [플랫폼 키] 와 [앱] > [제품 링크 관리] 에 사이트 주소: 지금은 `http://localhost:8457`, 배포 때 진짜 도메인으로 바꿈.
- [ ] **3-2. 호출 허용 IP 주소 (선택, 보안)** — [앱] > [플랫폼 키] > [REST API 키] > [호출 허용 IP 주소] (확인 필요). 등록한 IP 에서만 카카오 API 를 부를 수 있게 하는 기능.
  - **추천: 개발 중에는 끄기.** 집의 공인 IP 는 바뀌므로 켜 두면 어느 날 로그인이 갑자기 안 됩니다.
  - **배포 때 켜기:** 서버의 고정 IP 를 등록. → 소유자 선택.
- [ ] **3-3. HTTPS** — 카카오 API 는 HTTPS 만 받습니다. 우리 서버는 항상 `https://kauth.kakao.com`, `https://kapi.kakao.com` 을 부릅니다 (코드가 https 가 아닌 주소는 거부). 우리 화면은 노트북 시험 동안 http 여도 됩니다.
- [ ] **4. 동의항목** — [카카오 로그인] → [동의항목]: **닉네임(프로필 닉네임)만** "필수" 또는 "선택". 이메일·전화번호·성별·생일·프로필 사진은 **켜지 않음**.
- [ ] **5. 클라이언트 시크릿** — [앱] > [플랫폼 키] > [REST API 키] > [클라이언트 시크릿] (확인 필요): 코드 생성 → **사용함(활성화)**. 이 값을 아래 `KAKAO_CLIENT_SECRET` 에 넣음.
- [ ] **6. 환경 변수 4개** — 서버를 켜는 **같은 창**에서, 켜기 전에. **파일에 적지 않습니다.**

  세션 비밀값 만들기 (한 번, 결과를 복사):
  ```
  python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```
  cmd 창:
  ```
  set KAKAO_REST_API_KEY=여기에_REST_API_키
  set KAKAO_CLIENT_SECRET=여기에_클라이언트_시크릿
  set KAKAO_REDIRECT_URI=http://localhost:8457/auth/kakao/callback
  set HOMEFARM_SESSION_SECRET=위에서_만든_긴_값
  ```
  PowerShell 창이면 `$env:KAKAO_REST_API_KEY="..."` 처럼.
  - `KAKAO_REDIRECT_URI` 는 3번에 등록한 것과 **글자 하나까지 같아야** 합니다. 폰 시험이면 Wi-Fi IP 주소 쪽.
  - `HOMEFARM_SESSION_SECRET` 를 바꾸면 모든 사람이 로그아웃됩니다 (의도한 동작).
  - 하나라도 없으면 로그인 화면에 "카카오 로그인 설정이 없어요" 가 나오고 앱의 나머지는 그대로 돕니다.

## 2. 만든 것 (`homefarm.D/auth/`)

| 파일 | 내용 |
|---|---|
| `router.py` | 라우터 (`/auth`), 로그인 화면, `current_user(request)` (나중 소유자 확인용) |
| `kakao.py` | 카카오 호출 3개 (인가 주소, 토큰 교환, 사용자 정보). `urllib.request` (표준 라이브러리) |
| `session.py` | 서명 쿠키 (HMAC-SHA256, 표준 라이브러리) |
| `users.py` | `users` 표 |
| `settings.py` + `auth_config.json` | 설정값 (비밀값 아님) / 환경 변수 읽기 |
| `logredact.py` | 서버 접속 로그에서 `code`·`state` 가림 |
| `tests/test_auth.py` | 테스트 22개 (카카오는 가짜) |

**새 패키지 없음.** 앱의 `requirements.txt` 에 `httpx` 가 없어서 (venv 에는 있지만) 지시서대로 `urllib.request` 를 씀. 서명도 `itsdangerous` 가 없어 `hmac` 으로.

### 2-1. 주소

| 방법 | 주소 | 하는 일 |
|---|---|---|
| GET | `/auth/login` | 최소 로그인 화면 (앱 이름, 카카오 로그인 버튼, "닉네임만 사용해요"). `?msg=` 는 정해진 4개 코드만 (cancelled·failed·expired·logged_out), 다른 글은 안 보임 |
| GET | `/auth/kakao/login` | 무작위 `state` 를 만들어 10분짜리 서명 쿠키 (`hf_oauth_state`, 경로 `/auth/kakao`) 에 두고 카카오 인가 주소로 302 |
| GET | `/auth/kakao/callback` | ① `state` 확인 (틀리거나 쿠키가 없거나 지났으면 400, "로그인 시간이 지났어요") ② `error=access_denied` → `/auth/login?msg=cancelled` ("로그인이 취소됐어요") ③ `code` → 토큰 (시크릿 포함) → 사용자 정보 → 카카오 id·닉네임 → 사용자 찾기/만들기 → 세션 쿠키 → `/` 로 302 |
| POST | `/auth/logout` | 우리 세션 쿠키만 지움. **카카오 로그아웃은 부르지 않음** (토큰을 저장하지 않으므로 부를 토큰이 없음) |
| GET | `/auth/me` | `{logged_in, user_id, nickname, configured}` (+ 설정 없으면 `message`) |

### 2-2. 세션

- 쿠키 `hf_session`: `HttpOnly`, `SameSite=Lax`, https 로 열렸을 때만 `Secure`. 내용은 `user_id` 와 만료 시각뿐, `HOMEFARM_SESSION_SECRET` 로 서명.
- **기간 30일 — 제안.** (`auth_config.json` 의 `session_days`, 결정 1)
- 쿠키의 `user_id` 가 `users` 표에 없으면 로그인 안 된 것으로 봄 → 사용자 행을 지우면 바로 로그아웃.
- **카카오 토큰은 저장하지 않음.** 로그인 한 번에 메모리에서 쓰고 버림. 지금 토큰이 필요한 기능이 없음 (결정 2).

### 2-3. `users` 표 (D 의 SQLite, D6)

```
users(user_id INTEGER PRIMARY KEY, provider TEXT, provider_user_id TEXT, nickname TEXT,
      created_at TEXT, last_login_at TEXT, UNIQUE(provider, provider_user_id))
```
- DB 경로: 앱과 같은 설정 `FARM_DB`, 없으면 `C:/homefarm_data/homefarm_d.db` (D6). 폴더가 없으면 만듦.
- 사람에 대해 저장하는 것은 **닉네임뿐**. 다시 로그인하면 닉네임과 `last_login_at` 을 갱신, `created_at` 은 그대로.
- `provider_user_id` 는 카카오가 이 앱에만 주는 회원번호. 비밀값은 아니지만 로그에는 남기지 않음.

### 2-4. 안전 규칙 — 어떻게 지켰나

| 규칙 | 구현 | 테스트 |
|---|---|---|
| 키·비밀값은 환경 변수만 | `settings.py`, 파일에는 이름만 | 없는 변수 4가지 각각 |
| 설정 없으면 한국어 안내, 앱은 계속 | 503 + "카카오 로그인 설정이 없어요", `/auth/me` 는 200 | 가짜 `/api/plants` 가 계속 응답 |
| code·토큰·시크릿·카카오 응답을 로그에 안 남김 | 로그는 `login ok user_id=N`, 실패는 단계 + HTTP 상태만 | 로그 전체에서 키·시크릿·code·토큰·카카오 id·닉네임 검색 |
| (추가) 서버 접속 로그 | uvicorn 이 콜백 주소를 통째로 찍어 `code` 가 남는 것을 발견 → `?code=***&state=***` 로 가림 | 테스트 + 실제 uvicorn 으로 확인 |
| `state` 확인 (CSRF) | 서명 쿠키 + 상수 시간 비교, 한 번 쓰면 지움 | 틀린 state / 쿠키 없음 / 만료 |
| 로그인 뒤 열린 리다이렉트 없음 | `next` 받지 않음, 항상 `after_login_path` (`/`), 설정값도 앱 안 경로만 허용 | `next=https://evil…` 무시 |
| 쿠키 위조 | HMAC 확인, `state` 쿠키를 세션으로 못 씀 | 내용 바꾼 쿠키 / 서명 바꾼 쿠키 |

## 3. 버튼 디자인

시안과 임시 화면의 버튼은 **노란 바탕 + "카카오 로그인" 글자**뿐이고 카카오 로고 그림은 쓰지 않았습니다. **최종 버튼은 카카오 공식 디자인 가이드와 공식 리소스(로그인 버튼 이미지)를 따라야** 합니다 (배포 전 할 일).

## 4. 백업·CSV (D10)

백업 때 `backups/` 의 CSV 에 `users.csv` 를 더합니다 (`10_design.md` §3-1 표에 추가).
- 열: `user_id, provider, provider_user_id, nickname, created_at, last_login_at` (`users.CSV_COLUMNS`).
- 이 표에는 토큰·시크릿이 없으므로 내보낼 비밀값도 없음. 환경 변수는 백업에 넣지 않음.
- 복원 때 `provider_user_id` 가 있어야 같은 카카오 계정이 같은 `user_id` 로 이어짐.

## 5. 앱이 D 로 온 뒤 붙이는 방법

`homefarm.D/app/main.py` 에서 `app = FastAPI(...)` 아래:
```python
from auth import router as auth_router; app.include_router(auth_router)
```
(`homefarm.D/` 가 `sys.path` 에 있어야 함 — 시작 스크립트에서 `PYTHONPATH` 로.) 로그인 화면을 앱의 S-login 으로 바꾸려면 `auth_config.json` 의 `login_page_path` 만 바꿈.
로그인 없이는 앱을 못 쓰게 하는 것(아래 §6)은 이 한 줄과 별개의 작업입니다.

## 6. 기존 기록에 주인 붙이기 (설계만, 코드 없음)

### 6-1. 지금 앱의 저장 구조 (읽기만, `homefarm.C/alocasiafarm/alocasia-farm/main.py`)

앱은 `PLANTS`, `POTS`, `LEAVES`, `LEAF_FIXES`, `ENVIRONMENT`, `CALIB`, `SCANS` 를 전역 메모리에 두고 `state(key, value)` 표에 JSON 통째로 저장합니다. 즉 **한 집(한 사람)용** 구조입니다. 사진은 `PHOTO_DIR` 아래 파일.

### 6-2. 추천: "첫 로그인 사람이 전부 가져감, 한 번, 확인 화면"

1. D 의 DB 에 `app_owner` 설정 하나 (`state` 에 키 `owner_user_id`, 또는 작은 표). 처음엔 비어 있음.
2. 비어 있을 때 첫 로그인 → 확인 화면: "지금 있는 온실 N개, 식물 M개, 사진 K장을 {닉네임}님 기록으로 할까요?" [예] / [나중에].
3. [예] → `owner_user_id = user_id`, 그 뒤로 이 화면은 다시 안 나옴. 되돌리기는 ⚙ 설정이 아니라 DB 직접 (일부러 어렵게).
4. 주인이 아닌 사람이 로그인하면: "이 앱은 {주인 닉네임}님 기록이에요" — 읽기도 막음 (1단계). 여러 사람이 각자 기록을 갖는 것은 2단계: 온실 표 (D21) 에 `owner_user_id` 를 두고 식물·화분·스캔·사진은 온실을 따라감. 이건 앱의 전역 메모리 구조를 바꾸는 큰 일이라 따로 설계.

### 6-3. 확인이 필요한 주소 (지금 앱 기준)

1단계 (주인 한 명): 아래 전부에 "로그인했고 주인인가" 하나만 검사 (공통 의존성 하나, 주소마다 한 줄).
2단계 (여러 사람): "이 기록이 로그인한 사람 것인가" 를 기록마다.

| 종류 | 주소 | 2단계에서 확인할 것 |
|---|---|---|
| 화면 | `GET /` | 로그인 안 했으면 S-login 으로 |
| 읽기 — 전체 목록 | `GET /api/plants`, `/api/pots`, `/api/scans`, `/api/leaves`, `/api/water-log`, `/api/calibration`, `/api/environment`, `/api/placement`, `/api/placement/heatmap`, `/api/backup` | 내 온실 것만 걸러서 |
| 읽기 — 식물 하나 | `GET /api/plants/{pid}/photos`, `/leaves`, `/history`, `/status` | `pid` 가 내 것 |
| 사진 파일 | `GET /api/photos/{rel:path}` | 그 사진이 내 식물·스캔 것 (경로만으로는 모름 → 사진→식물 색인 필요) |
| 쓰기 — 식물 하나 | `POST /api/plants/{pid}/reanalyze`, `/rescan`, `/water`; `DELETE /api/plants/{pid}/water`; `PATCH /api/plants/{pid}`, `/move`, `/manual`; `DELETE /api/plants/{pid}` | `pid` 가 내 것 (move 는 옮길 자리도) |
| 쓰기 — 전체 | `POST /api/plants`, `/api/scan`, `/api/scan-multi`, `/api/pots`; `DELETE /api/pots`; `POST·DELETE /api/water-all`; `POST·DELETE /api/calibration`; `POST /api/environment`; `POST /api/placement/optimize`, `/apply`; `DELETE /api/leaves/fixes` | 내 온실 안에서만 |
| 쓰기 — 잎 | `PATCH /api/leaves/{leaf_id}` | 잎의 식물이 내 것 |
| 복원 | `POST /api/restore` | **가장 위험** (전체 덮어씀) — 주인만, 2단계에선 내 온실만 |
| 검사 안 함 | `GET /api/slots` (고정 격자), `GET /api/engine` (엔진 설정), `/static/*`, `/auth/*` | — |

## 7. 결정이 필요한 것

1. **세션 기간:** 30일 (제안) / 7일 / 브라우저 닫으면 끝.
2. **카카오 토큰 저장:** 안 함 (지금, 추천 — 필요한 기능 없음) / 저장 (카카오 로그아웃·연결 끊기·메시지 보내기가 필요해질 때. 그때는 DB 에 암호화해서, 별도 결정).
3. **콘솔이 사설 IP 리다이렉트를 안 받으면:** (a) 폰 시험은 배포 도메인까지 기다림 (추천, 노트북 `localhost` 로는 계속 시험) / (b) 임시 터널 주소 (예: ngrok·cloudflared — 외부 도구, 집 노트북이 인터넷에 열림) / (c) 폰 시험 동안만 D23 의 PIN 으로 대신하고 로그인은 끔.
4. **호출 허용 IP:** 개발 중 끔 (추천) / 켬.
5. **주인 아닌 사람 (§6-2 4):** 1단계에선 막음 (추천) / 읽기만 허용.

## 8. 한계

- 카카오 진짜 서버로는 시험하지 않았습니다 (키가 없음). 응답 모양은 카카오 문서 기준 (`id`, `kakao_account.profile.nickname`, 없으면 `properties.nickname`).
- 콘솔 메뉴 위치 일부는 "(확인 필요)".
- `Secure` 쿠키는 서버가 직접 https 일 때만 붙습니다. 배포에서 앞에 프록시가 https 를 받으면 `--proxy-headers` 설정이 필요 (배포 설계 때).
- 로그인 화면 `/auth/login` 은 임시 최소 화면입니다. 앱의 S-login 디자인은 시안 (`mockup/`).
- 기록 소유 (§6) 는 설계뿐, 지금 로그인해도 앱의 기록은 누구 것도 아닙니다.
- 로그아웃은 우리 쿠키만 지웁니다. 같은 브라우저에서 카카오 계정 자체는 로그인 상태로 남아, 다시 누르면 바로 들어옵니다.
