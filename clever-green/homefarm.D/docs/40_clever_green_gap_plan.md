# CLEVER-GREEN Phase 1 — 현재 ↔ 목표 차이와 계획 (2026-12-04)

분석과 계획만입니다. 코드·설치·계정 생성은 하지 않았습니다. `homefarm.C` 는 읽기만 했습니다.

- 기준 문서: `prompts/CLEVER_GREEN_개발계획_기술인수인계_2026-12-04.md` (아래 "기준").
- 지시서: `prompts/CLI_PROMPT_CLEVER_GREEN_PHASE1_GAP_ANALYSIS_PLAN_2026-12-04.md` + `prompts/CLI_ADDENDUM_CLEVER_GREEN_PHASE1_OWNER_ANSWERS_2026-12-04.md` (**추가 지시가 우선**).
- **rev 2 (같은 날):** `prompts/CLI_ADDENDUM_CLEVER_GREEN_PLAN_OWNER_ANSWERS_Q1_Q9_2026-12-04.md` 의 답 **D43–D50** 을 반영했습니다. 바뀐 절: §4-2, §4-5, §4-7, §7-1, §7-2, §7-3, §8, §9-1, §10, §11, §12, §13, 새 절 **§14 (코드 위치 — OneDrive 안)**, **§15 (Supabase 프로젝트 2개)**, **§16 (옛 화면 기능 5개)**. 앞 절과 §14–§16 이 다르면 뒤가 우선입니다.
- 결정 번호: 지시서의 D31–D35 와 추가 지시의 D36–D39 는 `decisions.md` 에 **D34–D42** 로 적었습니다 (D31–D33 이 이미 있어서). 이 문서는 새 번호를 쓰고 처음 나올 때 지시서 번호를 괄호에 적습니다.

| 지시서 번호 | 이 문서·`decisions.md` | 내용 |
|---|---|---|
| D31 | **D34** | CLEVER-GREEN 문서가 새 기준 |
| D32 | **D35** | 워크벤치 = 온실 |
| D33 | **D36** | 12-03 카카오 모듈 보류 |
| D34 | **D37** | 카카오 이메일 미정 |
| D35 | **D38** | 결제 연결 안 함 |
| D36 | **D39** | Next.js 로 단계 이전 |
| D37 | **D40** | 화면 글자는 "온실" |
| D38 | **D41** | 이전 없음, 빈 Supabase 로 시작 |
| D39 | **D42** | 개발 중 분석 서버는 노트북 |

경로 약어: `APP\` = `homefarm.C\alocasiafarm\alocasia-farm\`, `C\` = `homefarm.C\`, `D\` = `homefarm.D\`.
외부 사실은 2026-12-04 에 공식 문서를 읽어 확인했고 문장 끝에 [번호] 로 출처를 답니다 (§12). 문서에서 확인하지 못한 것은 **"확인 필요"** 로 적었습니다.

---

## 0. 한눈에 — 현재 ↔ 목표

| 구분 | 현재 | 목표 (기준 §3, D34·D39·D41·D42) | 차이 |
|---|---|---|---|
| 화면 | `APP\static\index.html` 한 파일 (113 KB) + three.js r128. D 시안 `D\mockup\` (가짜 데이터) | Next.js + TypeScript + Tailwind + shadcn/ui, 화면을 하나씩 이전 | 새 화면은 전부 새로 만듦. 시안이 설계도 |
| 서버 | FastAPI 한 개 (`APP\main.py` 3,157줄), 상태를 전역 메모리에 둠 | FastAPI 유지, 분석 전용. 요청마다 Supabase 토큰 확인 | 사용자 구분이 없는 구조 → 분석용 새 주소가 필요 |
| DB | SQLite `state(key,value)` JSON 7키 (`main.py:291`) | Supabase PostgreSQL + RLS, 사용자 UUID 기준 | 표를 새로 설계. 데이터 이전 없음 (D41) |
| 사진 | 노트북 폴더 `PHOTO_DIR` | Supabase Storage (사용자별 폴더) | 올리기·보기 경로 전부 바뀜 |
| 로그인 | 없음 (`D\auth\` 는 앱에 붙지 않은 모듈, 보류) | Supabase Auth + 카카오 | 새로 연결. `D\auth\` 는 쓰지 않음 (§4-6) |
| 분석 모델 | 노트북 CPU, 앱 프로세스 안 | 개발 중 노트북 → 배포 전 CPU 서버 (D42) | 주소·보안·"꺼져 있음" 처리 |
| 배포 | `127.0.0.1` 만 | Vercel (화면) + 서버 (분석), HTTPS, PWA | 전부 새로 |
| 결제 | 없음 | 지금 연결 안 함 (D38). 표 자리만 | — |
| Agent · MCP | 없음 | Phase 3 | 설계부터 필요 |

---

## 1. 구현된 기능 / 미구현 기능

| 기준 기능 | C 앱 (`APP\`) | `phone_analysis` (`C\`) | D 시안 (`D\mockup\`) | 없음 |
|---|---|---|---|---|
| **이미지 기반 반자동 등록 (온실 = 워크벤치)** | 전체 사진 한 장 → 포기 묶어 등록 `POST /api/scan` (`main.py:1864`), 여러 장 `scan-multi` (`:2151`). **받으면 바로 등록, "찾기만" 은 없음** (O10) | `organ_pipeline.analyze()` 사진 1장 → JSON, HTTP 주소 없음 (`C\docs\app_api.md` §6) | 식물장 스캔 4단계 (`D\docs\20_ui_spec.md` §13) | 온실 여러 개, 사용자별 온실 |
| **개체 관리** | 식물 등록·수정·이동·삭제 (`main.py:1813, 2765, 2867, 3143`), 사진 앨범 (`:2642`), 작물 `crop` (알로카시아·토마토, `app_api.md` §2.1) | — | S1-1 식물 탭, 작물 5종 설정 파일 (`20_ui_spec.md` §8) | 온실에 묶인 식물 (`greenhouse_id`) |
| **환경 관리** | 조명 배치 `env`, 선반 보정 `calib`, 배치 최적화 (`main.py:2952–3017`) — 온실 한 개 기준 | — | 온실 크기·빛 (D21), 온습도·흙배합 입력 (S2-1) | 온실별 환경, 센서 값 (A 는 나중, D11) |
| **자재** | 없음 | — | S1-2 (`stock_items`, D14) | 실제 구현 |
| **캘린더 · 재배 기록** | 물주기 달력 (`main.py:2428–2479, 2718`), 메모 1개 (`note`) | — | 달력에 사진·코멘트·물주기·관리 기록 (S1-1 기록, S1-3; D13) | 코멘트·관리 기록 저장 |
| **다시점 이미지 분석** | 개체 사진 1장 분석 (`:1813, 2293`), 여러 장은 **선반 원근 보정용** (`scan-multi`)이지 한 포기 다시점이 아님 | 포기·잎 상자 v14, SAM 잎 마스크 (제안), 상대 깊이, 잎자루 (소유자 선이 있을 때만) | 사진 종류 "식물 / 뿌리 (구현 중)" | **한 포기를 여러 각도로 찍어 합치는 분석** |
| **상태 분석 결과** | 상태 알림 11종 (`APP\status.py`, `app_api.md` §4), 잎 자기 편차 v2.1, 잎 쏠림 | `leaf_deviation.py`, `plant_state*.py` | "시연 결과" 4사례 (D26) — 목표 출력, 모델이 내는 것 아님 | 사례 수준의 판단을 내는 모델 |
| **시계열** | `growth_log` 이력 (`:2698`), 직전 기록 비교 (`prev_scan`), `model_changed` 표시 | CSV 표 설계 (`features.py`), 지금 디스크에 CSV 없음 (`00_survey.md` §5) | 달력 | 그래프 화면, 사용자별 저장 |
| **AI Agent** | — | — | — | **전부 없음** |
| **MCP** | — | — | — | **전부 없음** |
| 로그인 · 사용자별 데이터 | 없음 | — | S-login (카카오 버튼) | 실제 연결 |
| 3D 온실 보기 | three.js r128 (`APP\static\`) | — | `mockup\viewer3d.js` 399줄 (작물별 모양, 터치) | 실제 데이터 연결 |
| 커뮤니티 (D30·D31) | — | — | S3, S3-new | 실제 공유 (https 필요) |

등록된 모델 (`C\models\registry.json`): `canopy_detector_v14` v1 (`cv_only`), `leaf_box_detector_v14` v1 (`cv_only`), `h2_tomato` (`unscored`). 이 표시는 그대로 화면의 "근거 보기" 로 갑니다.

---

## 2. 현재 스택

| 층 | 현재 | 근거 |
|---|---|---|
| 프런트엔드 | HTML 한 파일 + 인라인 JS/CSS, 빌드 없음. three.js r128 (603 KB) + OrbitControls. API 는 상대 주소 `fetch('/api…')` 39곳 | `APP\static\index.html`, `main.py:3157` (`/static` 마운트), `:1733` (`/`) |
| 백엔드 | FastAPI + uvicorn, 파이썬 3.13 venv `.venvs\homefarm_c`. 주소 51개 (`main.py` 48 + `homefarm_ext.py:705–713` 3) | `APP\requirements.txt` (fastapi, uvicorn, python-multipart, pillow, requests, numpy) |
| 상태 | **전역 변수** `PLANTS, POTS, LEAVES, LEAF_FIXES, ENVIRONMENT, CALIB, SCANS` → 한 집(한 사람)용 | `main.py:223–247` |
| DB | SQLite 파일 하나, 표 하나 `state(key, value)` | `main.py:272, 291` |
| 사진 | 로컬 폴더 `PHOTO_DIR/YYYY-MM/…jpg`, `GET /api/photos/{rel}` 로 내보냄. 520 px 미리보기는 **base64 로 식물 기록 안에** | `main.py:285, 2494, 1725` |
| 분석 | 로컬 v14 (ultralytics·torch), SAM 2.1 base+ (`C\models\`, 714 MB), 깊이 모델, 선택으로 Roboflow API (키는 환경 변수) | `APP\providers\`, `C\phone_analysis\providers\`, `app_api.md` §1 |
| 인증 | **없음.** CORS 설정도 없음 (같은 주소에서만 부르는 전제) | `main.py` 에 `add_middleware` 없음 |
| 테스트 | 앱 `test_*.py` 루프: 511 통과 + 기존 leafcolor 실패 3. `C\` pytest 243. `D\auth\tests` 22 | `handoff/LOG.md:226`, `D\README.md` |
| 저장소 | C·D 모두 git 저장소 아님, OneDrive 안 | `00_survey.md` §1 |
| D 쪽 코드 | 앱은 아직 D 로 복사되지 않음 (`D\app\` 없음). 있는 것은 `auth\`, `mockup\`, 문서 | `D\README.md` |

---

## 3. DB · 인증 구조

### 3-1. 현재 → 제안 (PostgreSQL, 빈 상태로 시작 — D41)

원칙: 모든 표에 **`user_id uuid`** (= Supabase `auth.users.id`) 를 직접 둡니다. 그러면 RLS 가 표마다 같은 한 줄이 됩니다. 이메일은 식별자로 쓰지 않습니다 (기준 §5.3). 표·API 이름은 `workbench`, 화면 글자는 "온실" (D40).

| 현재 (`state` 키 · D 설계) | 새 표 | 주요 열 | RLS (한 줄) |
|---|---|---|---|
| — | `profiles` | `user_id` PK → `auth.users` `on delete cascade`, `nickname`, `created_at` | 본인 행만 읽기·고치기 |
| D `greenhouses` (`20_ui_spec.md` §3-1) + `state.pots / env / calib / leaf_fixes` | `workbenches` | `id`, `user_id`, `name`, `width_cm`, `depth_cm`, `light_type`, `memo`, `pots jsonb`, `env jsonb`, `calib jsonb`, `leaf_fixes jsonb`, 시각 | `user_id = auth.uid()` |
| `state.plants` (맨 위 값) | `plants` | `id`, `user_id`, `workbench_id`, `name`, `crop`, `note`, `soil`(마르는 속도, D24), `soil_mix`, `leaf_type`, `pos/x/z/rot`, `water_interval_days`, `latest jsonb`(마지막 분석값), `manual` | 같음 |
| `plants[*].water_log` | `water_logs` | `plant_id`, `user_id`, `watered_on date` | 같음 |
| `plants[*].growth_log`, `prev_scan` | `observations` (분석 결과 · 시계열) | `id`, `plant_id`, `user_id`, `on_date`, `src`(add/scan/rescan/manual), `engine`, `model_name`, `model_version`, `values jsonb`, `photo_id`, `created_at` | 같음. **고치지 않고 더하기만** (D10 의 "원래 값은 남긴다") |
| `plants[*].photo_log`, `PHOTO_DIR` | `photos` | `id`, `user_id`, `plant_id`(NULL 가능), `scan_id`(NULL 가능), `kind`(plant/scan/overlay/thumb), `storage_path`, `taken_on`, `width`, `height`, `sha256` | 같음 |
| `state.scans` | `scans` | `id`, `workbench_id`, `user_id`, `at`, `photo_id`, `kind`, `result jsonb` | 같음 |
| `state.leaves` | `leaves` | `id`, `plant_id`, `user_id`, `scan_id`, `data jsonb` | 같음 |
| D `day_comments` | `day_comments` | `20_ui_spec.md` §3-1 그대로 + `user_id` | 같음 |
| D `care_logs` (D13) | `care_logs` | 그대로 + `user_id` | 같음 |
| D `analysis_inputs` (`soil_mix` 포함, D24) | `analysis_inputs` | 그대로 + `user_id` | 같음 |
| D `stock_items` (D14) | `stock_items` | 그대로 + `user_id` (자재는 사용자 단위) | 같음 |
| D `corrections` (D10) | `corrections` | `10_design.md` §4 그대로 + `user_id` | 같음 |
| D `posts` (D31) | `posts` — **나중** | 그대로 + `user_id` | 같음 |
| — | `entitlements` — **나중** (D38, 기준 §6) | `user_id`, `kind`(`workbench_slot` / `analysis_subscription`), `quantity`, `valid_until`, `source` | 본인은 **읽기만**. 쓰기는 서버만 (결제 연결 때) |
| D `import_log`, `imp_c_*`, `plant_aliases`, `users` | **만들지 않음** | `phone_analysis` CSV 가져오기와 자체 로그인용이었음 | — |

- 기준 §5.3 의 그림과 대응: User → `profiles` / Workbench → `workbenches` / Plant → `plants` / Images → `photos` / Management Logs → `water_logs`·`care_logs`·`day_comments` / Analysis Results → `observations` / Calendar → 위 기록을 날짜로 모아 보는 화면 (표 없음) / Inventory → `stock_items` / Subscription → `entitlements` (나중).
- RLS 는 표마다 켜고, 정책은 `to authenticated using (user_id = (select auth.uid())) with check (같은 식)`. 자식 표에 `user_id` 를 따로 두므로 조인 없이 검사됩니다. 식물을 다른 사람의 온실에 붙이는 것은 `workbench_id` 외래 키 + 같은 `user_id` 검사로 막습니다.
- `user_id` 외래 키는 `references auth.users on delete cascade` — 탈퇴 때 행이 함께 지워집니다 [S8].
- 미리보기 그림은 DB 에 넣지 않고 Storage 에 둡니다 (지금은 base64 로 기록 안, `main.py:1725`; 무료 DB 는 500 MB [S9]).
- 날짜 열(`on_date`, `watered_on`)은 **사용자 화면의 날짜**를 그대로 받습니다. 서버 시각(UTC)으로 날짜를 만들면 한국 밤 기록이 전날로 들어갑니다.

### 3-2. Storage

| 항목 | 제안 |
|---|---|
| 버킷 | `photos` 하나, 비공개 |
| 경로 | `<user_id>/<workbench_id>/<yyyy-mm>/<photo_id>.jpg`, 미리보기 `…_thumb.jpg`, 분석 겹쳐 보기 `…_overlay.jpg` |
| 규칙 | 경로 첫 폴더가 본인 UUID 일 때만 올리기·읽기·지우기. Supabase 문서의 예시 정책 모양 그대로: `(storage.foldername(name))[1] = (select auth.jwt()->>'sub')` [S7] |
| 화면에서 보기 | 서명 주소 (만들 때 정책을 검사) [S7]. 유효 시간은 구현 때 정함 |
| 크기 | 올리기 전에 브라우저에서 줄임 (§6). 무료 플랜: 저장 1 GB, 파일 하나 50 MB, 그림 변환 기능 없음 [S9][S10] → 미리보기도 브라우저에서 만들어 함께 올림 |

### 3-3. 누가 DB 에 쓰는가 — 추천

| 일 | 길 | 이유 |
|---|---|---|
| 기록 (온실·식물·물주기·코멘트·관리 기록·자재·사진 올리기) | **화면 → Supabase 직접** (RLS 가 지킴) | 노트북이 꺼져 있어도 저장됨 — D42 의 "기록은 저장됩니다" 가 이 구조에서 나옴 |
| 분석 | 화면 → FastAPI (토큰 첨부) → FastAPI 가 **그 사용자의 토큰으로** Storage 에서 사진을 읽고 `observations` 에 씀 | 서버에 만능 키(service role)를 두지 않아도 됨. 노트북에 만능 키가 없으면 새어 나갈 것도 없음 |
| 탈퇴 · (나중) 결제 권한 | Next.js 서버 쪽 (Vercel 환경 변수의 비밀 키) | 만능 키가 필요한 유일한 곳. 노트북이 꺼져 있어도 탈퇴 가능 |

다른 안: 모든 읽기·쓰기를 FastAPI 로 (화면은 Supabase 를 직접 안 부름). 권한 검사가 한 곳에 모이지만 노트북이 꺼지면 **기록도 안 되고**, 지금 앱의 전역 메모리 구조를 사용자별로 바꾸는 큰 수정이 필요합니다. 비추천.

---

## 4. 카카오 로그인에 필요한 변경

> **rev 5 (2026-12-04, 1-C 실행 중, D54):** 아래 §4-1 – §4-5 는 Supabase 의 **기본 Kakao 제공자**를 전제로 썼습니다. 실제로 해 보니 기본 제공자는 카카오에 `account_email`·`profile_image` 까지 항상 요청하고, 닉네임만 켠 앱에서는 카카오가 `KOE205` 로 거부합니다 ("Allow users without an email" 을 켜도 같음). 그래서 **Custom Provider (OIDC) `custom:kakao`** 를 씁니다 — 발급자 `https://kauth.kakao.com`, 범위 `openid, profile_nickname`, 카카오 앱의 OpenID Connect ON. 화면 코드는 `signInWithOAuth({ provider: 'custom:kakao' })`. 콜백 주소·세션·토큰 확인 방식은 아래와 같습니다. 탈퇴 때 쓰는 회원번호 (§4-7) 가 custom provider 의 identity 에서 어느 칸에 들어오는지는 첫 로그인 뒤에 확인합니다.

### 4-1. 흐름

```
화면 (Next.js)  ── signInWithOAuth({provider:'kakao'}) ──▶  Supabase Auth  ──▶  카카오 동의 화면
화면  ◀── 세션 쿠키 (@supabase/ssr) ──  Supabase Auth  ◀── 카카오 (Redirect URI = Supabase 콜백)
화면  ── Authorization: Bearer <액세스 토큰> ──▶  FastAPI (서명 확인 → sub = 사용자 UUID)
```

- 화면 코드는 `supabase.auth.signInWithOAuth({ provider: 'kakao' })` [S1].
- Next.js 에서는 `@supabase/supabase-js` + `@supabase/ssr`. 세션은 쿠키 (`sb-<project_ref>-auth-token`). 서버 컴포넌트는 쿠키를 못 쓰므로 토큰을 새로 고치는 **Proxy 파일**이 필요: Next.js 16 이상은 `proxy.ts`, 15 이하는 `middleware.ts` (틀리면 세션이 갱신되지 않아 로그아웃됨). 서버 코드에서는 `getSession()` 을 믿지 말고 `getClaims()` 를 씀 [S4].

### 4-2. 카카오 콘솔 (소유자가 할 일)

| # | 할 일 | 근거 |
|---|---|---|
| 1 | 앱 만들기, [카카오 로그인] > [사용 설정] > [상태] ON (OFF 면 `KOE004`) | [K2] |
| 2 | [앱] > [플랫폼 키] > [REST API 키] 확인 → Supabase 의 client ID | [K3][S1] |
| 3 | 같은 곳의 **리다이렉트 URI = `https://<project-ref>.supabase.co/auth/v1/callback`** (우리 화면 주소가 아님). 등록한 값과 완전히 같아야 하고 틀리면 `KOE006` | [S1][K2] |
| 4 | 클라이언트 시크릿: 새 REST API 키는 **켜진 상태로 만들어짐** → 값을 Supabase 에 넣음 | [K2][S1] |
| 5 | [카카오 로그인] > [동의항목]: **닉네임만** (기본 제공, 심사 없음). 이메일·프로필 사진은 켜지 않음 (D43) | [K4] |
| 6 | 앱 기본 정보: 앱 이름 **CLEVER-GREEN** (D44; 사용자에게 보임 — 실제 서비스와 같게). 개발용 앱을 따로 둘지는 §15-3 | [K6] |
| 7 | 버튼: 공식 디자인 가이드 — 바탕 `#FEE500`, 말풍선 심볼 필수, 글자 "카카오 로그인", 모서리 12 px. **시안의 "노란 바탕 + 글자만" 버튼은 가이드에 맞지 않음** (심볼 없이 구성 불가) | [K5] |

12-03 문서 (`30_kakao_login.md` §1) 와 달라지는 것: 리다이렉트 URI 가 우리 서버(`localhost:8457/auth/kakao/callback`)에서 Supabase 콜백으로, 환경 변수 4개(`KAKAO_*`, `HOMEFARM_SESSION_SECRET`)는 필요 없어지고 키·시크릿은 Supabase 대시보드에 넣습니다. 사설 IP 리다이렉트 걱정(`30_kakao_login.md` §7-3)도 없어집니다.

### 4-3. Supabase 쪽 설정

- Auth > Providers > Kakao: REST API 키, 클라이언트 시크릿 [S1].
- URL Configuration: Site URL = 운영 주소. Redirect URLs 에 개발용 `http://localhost:3000/**` 와 Vercel 미리보기 `https://*-<계정>.vercel.app/**` 를 더함. 운영 주소는 정확한 경로로 [S3]. → 기준 §5.2 "개발·운영 Redirect URL 분리".
- 신규 사용자는 첫 로그인 때 `auth.users` 에 자동 생성. `profiles` 행은 트리거 또는 첫 화면에서 만듦 (구현 때 정함).

### 4-4. FastAPI 가 토큰을 확인하는 방법

| 안 | 내용 | 장단점 |
|---|---|---|
| **(a) 추천** 공개 키로 직접 확인 | `GET https://<project>.supabase.co/auth/v1/.well-known/jwks.json` 의 키로 서명 확인 (새 프로젝트는 비대칭 키가 기본, ES256 권장). 키는 10분쯤 캐시. `sub` = 사용자 UUID, `exp` 확인, `role` = `authenticated` [S2][S4] | 요청마다 네트워크 호출 없음. **새 파이썬 패키지 1개** (JWT 서명 확인 라이브러리 — 설치는 구현 단계에서 승인받음) |
| (b) Supabase 에 물어보기 | 요청마다 `GET /auth/v1/user` 에 토큰을 넘김 [S2] | 새 패키지 없음 (`requests` 로 됨). 요청마다 한 번 더 왕복, Supabase 가 느리면 같이 느림 |
| (c) 공유 비밀값(HS256)으로 확인 | — | Supabase 가 권하지 않음 [S2]. 쓰지 않음 |

- 액세스 토큰은 기본 1시간, 새로 고침 토큰은 한 번만 쓸 수 있고 화면 라이브러리가 자동 갱신 [S5]. 탈퇴해도 이미 나간 액세스 토큰은 만료 전까지 유효 [S8] → 긴 작업 전에 서버가 사용자 존재를 다시 볼 필요는 없고, 만료 1시간을 그대로 둠.
- `aud` 값은 읽은 문서에 없었습니다 — 구현 때 실제 토큰으로 확인 (**확인 필요**).
- 지금 앱의 주소 51개 중 어디에 검사가 필요한지는 `30_kakao_login.md` §6-3 의 표를 그대로 점검표로 씁니다.

### 4-5. 이메일 두 길 (D37) — **(a) 로 정해짐 (D43)**

**D43: 이메일 없이 시작.** `account_email` 을 요청하지 않고, Supabase Kakao 설정의 "Allow users without an email" 을 켭니다 (dev·prod 두 프로젝트 모두). 동의항목은 닉네임만. 비즈 앱 전환은 결제를 붙일 때 다시 봅니다. 아래 표는 그때를 위한 기록입니다.
남은 확인 (1-C 에서 실제 로그인으로): Supabase 가 카카오에 어떤 동의항목을 요청하는지는 문서에 없습니다 [S1]. 프로필 사진·이메일을 꺼 둔 상태에서 로그인이 되는지 먼저 봅니다. 안 되면 멈추고 보고합니다.

| | (a) 이메일 없음 | (b) 비즈 앱 전환 후 이메일 |
|---|---|---|
| 카카오 | `account_email` 을 요청하지 않음. 닉네임만 | 비즈 앱 전환. 사업자등록번호가 없으면 **개인 개발자 비즈 앱 전환** (본인인증 + 약관 동의) 가능 [K6]. 이메일 **필수 동의**는 비즈 앱 기능 [K6]. 권한이 필요한 동의항목은 추가 기능 신청·심사 (영업일 3–5일), 개인정보 처리방침 주소 필요 [K2] |
| Supabase | Kakao 설정에서 **"Allow users without an email"** 켬 [S1] | 그대로 |
| 우리 DB | 바뀌는 것 없음 (식별자는 UUID) | 바뀌는 것 없음. 이메일은 `auth.users` 에만 |
| 생기는 것 | 연락 수단 없음 (공지·문의 답·결제 영수증을 보낼 곳이 없음) | 연락 가능. 수집 항목이 하나 늘어 개인정보 처리방침에 목적을 적어야 함 |
| 나중에 바꾸기 | (a) → (b) 가능. 기존 사용자는 다음 로그인 때 동의 화면을 다시 봄 (**확인 필요**) | (b) → (a) 는 설정만 |

비즈 앱이 아닌 앱이 이메일을 "선택 동의" 로 받을 수 있는지는 읽은 범위에 없었습니다 (**확인 필요** — 콘솔에서 바로 보임).
Supabase 문서는 동의항목으로 `profile_image`, `profile_nickname` 을 함께 적습니다 [S1]. 프로필 사진을 끄고도 로그인이 되는지는 문서에 없어 구현 때 확인합니다. 기준 §5.1 은 "최소한의 항목만".

### 4-6. `D\auth\` (보류, D36) — 다시 쓰는 것 / 버리는 것

| 파일 | 판단 | 이유 |
|---|---|---|
| `kakao.py` (인가 주소·토큰 교환·사용자 정보) | 쓰지 않음 | Supabase 가 함. 탈퇴 때 "연결 끊기" 호출을 직접 해야 하면 이 파일의 호출 방식만 참고 |
| `session.py` (HMAC 쿠키), `users.py` (`users` 표), `router.py` (`/auth/*`) | 쓰지 않음 | Supabase 세션, `auth.users` + `profiles`, Supabase 콜백이 대신 |
| `settings.py` + `auth_config.json` | 쓰지 않음 | 환경 변수 이름이 달라짐 |
| `logredact.py` | 참고로 둠 | 콜백이 우리 서버로 오지 않아 `code` 가 로그에 남을 일이 없음. 토큰을 로그에 남기지 않는 규칙은 계속 |
| `tests/test_auth.py` 22개 | 대상 코드가 쓰이지 않으므로 기준선에서 뺌 | 폴더는 지우지 않음 (D36) |
| `docs/30_kakao_login.md` §6-3 (주소별 소유 확인표), §3 (버튼), 시안 S-login | **다시 씀** | 점검표·화면으로 |
| `30_kakao_login.md` §6-2 ("첫 로그인 사람이 기존 기록을 가져감") | 필요 없어짐 | 가져갈 기록이 없음 (D41) |

### 4-7. 로그아웃 · 탈퇴

- 로그아웃: Supabase 세션만 끝냄. 브라우저의 카카오 로그인 상태는 남음 (12-03 과 같음).
- **탈퇴 = 즉시 전부 삭제 (D48).** 카카오는 "반드시 탈퇴 과정에 [연결 해제] 요청을 포함" 하라고 요구합니다 [K1].

**카카오 연결 끊기 — 문서로 확인함 (rev 2).** `POST https://kapi.kakao.com/v1/user/unlink`, 인증은 두 가지 [K3]:

| 방법 | 헤더·값 | 우리 경우 |
|---|---|---|
| 사용자 액세스 토큰 | `Authorization: Bearer ${ACCESS_TOKEN}` | Supabase 는 카카오 토큰을 **DB 에 저장하지 않음** [S12] → 탈퇴 시점에 토큰이 없을 수 있어 쓰지 않음 |
| **서비스 앱 어드민 키 (채택)** | `Authorization: KakaoAK ${SERVICE_APP_ADMIN_KEY}`, 본문 `target_id_type=user_id`, `target_id=<카카오 회원번호>` | 회원번호는 Supabase identity 의 `provider_id` ("the user's OAuth account ID") [S13]. 응답 `{"id": 회원번호}` |

어드민 키는 Next.js 서버 환경 변수에만 둡니다 (브라우저·노트북·파일에 없음). 남은 확인 (1-C): 카카오 identity 의 `provider_id` 가 실제로 회원번호 숫자인지 — 시험 계정으로 봅니다.

**삭제 순서** (Next.js 서버 쪽 한 곳에서, 비밀 키 사용):

| # | 단계 | 실패하면 |
|---|---|---|
| 0 | 로그인 확인 (`getClaims`) + 화면에서 한 번 더 확인 ("모든 기록과 사진이 지워지고 되돌릴 수 없어요") | 중단 |
| 1 | identity 에서 카카오 회원번호 읽기, `photos` 표에서 이 사용자의 Storage 경로 전부 읽기 | 중단 (아무것도 안 바뀜) |
| 2 | **카카오 연결 끊기** | 중단. 다시 시도 가능 |
| 3 | **Storage 파일 삭제**: 표의 경로 + `<user_id>/` 아래를 다시 나열해 남은 것까지. 한 번에 1,000개까지 [S14]. SQL 로 `storage.objects` 를 지우지 않음 (파일이 남음) [S14] | 중단. 다시 로그인하면 (카카오 동의 화면이 다시 나옴) 같은 계정으로 돌아와 다시 시도 |
| 4 | **`auth.admin.deleteUser(id)`** (완전 삭제, 서버에서만) [S15] → `on delete cascade` 로 모든 표의 행 삭제, 세션·새로 고침 토큰 무효 [S8]. 파일이 남아 있으면 이 단계가 거부됨 [S8] → 3 이 끝났다는 확인도 됨 | 3 부터 다시 |
| 5 | 화면: 세션 지우고 로그인 화면으로 | — |

2 를 먼저 하는 이유: 뒤 단계가 실패해도 사용자가 다시 로그인해 이어서 지울 수 있습니다. 반대 순서로 하다 2 가 실패하면 우리 쪽 기록은 없는데 카카오 연결만 남고, 회원번호도 이미 지워져 다시 부를 수 없습니다.
이미 나간 액세스 토큰은 최대 1시간 유효합니다 [S8]. 그 사이 DB 는 행이 없어 아무것도 안 나오고, 분석 서버는 사진을 Storage 에서 읽으므로 읽을 것이 없습니다.

**확인 방법** (Phase 1-C 에서 로그인과 함께 만들고, Phase 5 에서 다시): 시험 사용자 A·B 를 만들고 A 에 온실·식물·사진을 넣은 뒤 A 를 탈퇴 → ① 모든 표에서 A 의 `user_id` 행 0개 ② Storage `<A>/` 아래 0개 ③ `auth.users` 에 A 없음 ④ 연결 끊기 응답의 `id` 가 A 의 회원번호, A 로 다시 로그인하면 카카오 동의 화면이 **처음처럼** 나오고 새 UUID 가 생김 ⑤ B 의 행·파일 수는 그대로 ⑥ 3 단계 중간에 일부러 실패시킨 뒤 다시 시도해 끝까지 감.
소유자용 전체 내보내기 파일 (§8-2) 에 탈퇴한 사람의 기록이 남는 문제는 Q7 과 함께 정해야 합니다 (§11).

---

## 5. PWA 전환에 영향을 주는 구조 문제

| # | 문제 | 근거 | 대응 (어느 단계) |
|---|---|---|---|
| 1 | 화면과 API 가 한 주소라는 전제: 상대 주소 `fetch('/api…')` 39곳, CORS 없음 | `APP\static\index.html`, `main.py` | 새 화면은 분석 서버 주소를 설정값으로. FastAPI 에 허용 출처 목록 (Phase 1) |
| 2 | 상태가 전역 메모리 → 사용자 구분 불가, 서버를 여러 개 띄울 수 없음 | `main.py:223–247` | 분석용 새 주소는 상태를 갖지 않음 (§7-2). 옛 주소는 옛 화면 전용으로 남김 |
| 3 | 사진이 로컬 경로 (`PHOTO_DIR`, `/api/photos/{rel}`) | `main.py:285, 2494` | Storage 경로 + 서명 주소 |
| 4 | HTTPS 아님 (`127.0.0.1`). 설치·서비스 워커·파일 공유는 HTTPS 필요 (localhost 는 예외) | [M1][M6] | Vercel 은 HTTPS. 노트북 서버는 §7-3 |
| 5 | HTTPS 화면은 http 서버를 못 부름 (혼합 콘텐츠) | 브라우저 규칙 | 배포된 화면 ↔ 노트북은 터널이 필요 (§7-3) |
| 6 | 서비스 워커·manifest 없음 | `index.html` (0건) | Phase 5. Next.js 는 `app/manifest.ts`, 서비스 워커 파일, 선택으로 Serwist 를 안내 [N1] |
| 7 | 미리보기를 base64 로 응답에 넣음 → 목록이 무겁고 캐시 안 됨 | `main.py:1725` | Storage 의 작은 그림으로 |
| 8 | 분석이 오래 걸림: v14 약 2.5 s, SAM +5.7 s (잎 3장, RAM 1.5 GB), 식물장 한 장 약 26 s, 첫 호출 60 s | `handoff/LOG.md:221`, `app_api.md` §6 | 화면은 기다리는 표시 + 다시 시도. 긴 것은 "요청 → 나중에 결과" 방식 (Phase 3) |
| 9 | 3D: three.js 603 KB + WebGL | `APP\static\three.min.js` | 3D 탭을 열 때만 불러옴, 탭을 떠나면 정리 (시안이 이미 함, `20_ui_spec.md` §5) |
| 10 | 오프라인 기록 (기준 §4.2): 지금은 서버 없이는 아무것도 안 됨 | — | Phase 5: IndexedDB 임시 저장 → 연결되면 올림. Background Sync 는 일부 주요 브라우저에서 안 됨 [M4] → **화면을 열 때 올리는 방식**으로 설계 |
| 11 | 사용자 데이터 캐시 (기준 §4.2 "무분별하게 캐싱하지 않는다") | — | 서비스 워커는 정적 파일만 캐시, API 응답·사진은 캐시 안 함. 로그아웃 때 임시 저장 비움 |
| 12 | 설치된 iOS 웹앱에서 카카오 로그인이 앱 밖(Safari)으로 나가 세션이 따로 생길 수 있음 | 문서에서 확인 못 함 (**확인 필요**) | 기준 §5.4 대로 실제 기기 시험. **Phase 1 로그인 직후 한 번, Phase 5 에서 다시** |

---

## 6. 모바일 호환성 문제

| # | 항목 | 현재 | 대응 |
|---|---|---|---|
| 1 | 반응형 | 옛 화면: viewport 는 있으나 `@media` 0건, 고정 위치 7곳 → PC 화면. 시안: 모바일 우선, 최대 폭 480 px | 새 화면은 시안 기준 + 넓은 화면 배치 추가 (기준 §4.1) |
| 2 | Hover 의존 | 옛 화면 `:hover` 7곳, 끌어 놓기(`dragstart`) | 새 화면은 누르기만으로 동작. 끌어 놓는 화분 이동은 "누르고 → 자리 고르기" 로 |
| 3 | 카메라·업로드 | 파일 입력 8개, `accept="image/*"`, `capture` 없음 (`index.html:114–330`) | "사진 찍기" 는 `capture="environment"`, "앨범" 은 없이. PC 에서는 보통 파일 고르기로 열림 [M3] |
| 4 | 이미지 크기 | 원본을 그대로 올림. C 의 폰 원본은 장당 약 1.6–3.2 MB (`00_survey.md` §11) | 올리기 전에 긴 변 기준으로 줄이고 방향을 바로잡고 **위치 정보(EXIF)를 뺌.** 줄인 크기에서 v14 결과가 같은지 확인 필요 — 탐지기가 입력 크기에 민감했음 (`handoff/LOG.md:227`, 1024 에서 0개 / 640 에서 잡힘) |
| 5 | HEIC | 앱 코드에 HEIC 처리 없음 | 브라우저에서 JPEG 로 다시 그려 올림. iPhone 에서 실제 확인 (**확인 필요**) |
| 6 | Safe Area | 옛 화면 0건. 시안은 `viewport-fit=cover` + `env(safe-area-inset-*)` (`mockup\index.html:5`, `style.css:35, 51`) | 시안 방식 유지 |
| 7 | 터치 3D | 시안: 한 손가락 회전·두 손가락 확대. 실제 폰 시험은 안 함 (`20_ui_spec.md` §10) | Phase 2 폰 확인 항목 |
| 8 | iOS 설치 | 설치 버튼 이벤트가 iOS Safari 에 없음 → "공유 → 홈 화면에 추가" 안내를 직접 보여 줘야 함. iOS 16.4 부터 Safari·Chrome·Edge 에서 설치 | [N1][M1] |
| 9 | iOS 푸시 | iOS 16.4+, **홈 화면에 추가한 웹앱만**, 버튼을 누른 뒤에만 권한 요청 가능 | [W1][N1] |
| 10 | iOS 저장소 | Safari 는 7일 동안 사용이 없으면 스크립트가 만든 데이터를 지울 수 있음 (서버가 준 쿠키는 예외) → 임시 기록을 오래 두면 안 됨. 홈 화면 앱이 이 규칙에서 빠지는지는 문서에 없음 | [M5] |
| 11 | 공유 (D31) | 파일 공유는 HTTPS + 버튼을 누른 순간에만. 지원 여부를 먼저 검사 | [M6] |
| 12 | 카카오톡 안 브라우저 | 링크를 카카오톡에서 열면 인앱 브라우저 (UA 에 `KAKAOTALK`). 일부 로그인 옵션이 다름 | [K3][K4] — 폰 확인 항목 |
| 13 | 연결 끊김 | 처리 없음 | 기록: 실패하면 화면에 남기고 다시 시도. 분석: §7-3 의 안내 문구 |

---

## 7. 기존 기능을 유지하며 확장하는 방법

프런트엔드는 **Next.js 로 단계 이전**으로 정해졌습니다 (D39). 아래는 그 길의 계획입니다.

### 7-1. 화면이 옮겨 가는 순서

| 순서 | 새 화면 (시안 ID) | 데이터 | 옛 화면에서 대신하는 것 | 분석 서버 필요 |
|---|---|---|---|---|
| 0 | 뼈대: 로그인 (S-login), 홈 (S0), 아래 탭, 설정의 로그인 줄 (S4) | Supabase Auth | — | 아니오 |
| 1 | 온실 목록·추가·삭제 (S1, S1-new) | `workbenches` | — (옛 화면은 온실 한 개) | 아니오 |
| 2 | 온실 상세 — 식물 탭, 식물 한 개씩 등록, 사진 올리기·앨범 | `plants`, `photos`, Storage | 식물 목록·모달·앨범 | 아니오 (사진만 저장, 분석은 5에서) |
| 3 | 기록 달력: 물주기·코멘트·관리 기록 (S1-1 기록, S1-3) | `water_logs`, `day_comments`, `care_logs` | 물주기 달력 | 아니오 |
| 4 | 자재 (S1-2) | `stock_items` | — | 아니오 |
| 5 | 식물 분석 (S2, S2-1, S2-2, S2-3) + 식물 카드의 분석값·상태 알림 | `observations`, `analysis_inputs` | 개체 사진 분석, 이력 | **예** |
| 6 | 식물장 스캔 4단계 (D29) | `scans`, `plants` | 탑뷰 스캔 | **예** |
| 7 | 3D 탭 | `workbenches`, `plants` | 3D 온실 | 아니오 |
| **8** | **화분 자리 지정 + 선반 모서리 보정** (D47) — 온실 상세의 스캔 쪽 설정 | `workbenches.pots`, `.calib` | 🪴 화분 자리 지정, 📏 선반 모서리 지정 | **예** (§16) |
| **9** | **여러 장 + 원근 보정** (D47) | `scans`, `plants`, `leaves` | 📐 여러 장, 🎯 화분 기준으로 스캔 | **예** |
| **10** | **잎 옮기기** (D47) — 잎 지도에서 누르고 → 옮길 식물 고르기 | `leaves`, `plants`, `workbenches.leaf_fixes` | 잎 지도 끌어 놓기 | 아니오 (DB 함수) |
| **11** | **조명 배치 · 최적화** (D47) — 3D 탭 안 | `workbenches.env`, `plants` | 조명 설정, 배치 점수, 빛 지도, 옮기기 제안 | **예** |
| 12 | 설정 (내 기록 내보내기), 커뮤니티 공유 (S3-new) | — | 백업 | 아니오 |

- **(2026-12-04 고침, D56) 식물장 스캔 화면이 순서 1–5 보다 먼저 왔습니다.** 순서 6 의 화면 (자동 등록 흐름: 사진 → 분석 중 → 결과 → 확인 필요·수정 시트 → 재스캔 → 스캔 기록) 과 온실 상세의 식물·3D·스캔 탭이 `web/` 에 **가짜 데이터로** 먼저 만들어졌습니다 (`web/lib/scan/`, `web/components/scan/`). 표의 순서 6 은 이제 "4단계" 가 아니라 자동 등록 흐름이고, 남은 일은 분석 서버 (`/v1/scan`) 와 Supabase 에 잇는 것 — 화면은 `ShelfScanRepository` 인터페이스만 보므로 구현 파일 하나를 바꿉니다. 순서 7 (3D 탭) 은 줄-칸 자리로 화분을 놓는 것까지 됐고 실제 크기·잎 수 연결이 남았습니다. 순서 1–5 는 그대로 남아 있습니다 (온실 목록·추가, 사진, 달력, 자재, 식물 분석).
- **(2026-12-04 고침) 아래 줄의 "O10: 찾기만 하고 등록은 3단계 확인 뒤" 는 D56 로 바뀌었습니다:** 분석 결과가 오면 `auto` 는 바로 등록하고 `needs_check` 만 묻습니다. 되돌리기가 그 안전장치입니다 (D61).
- **D47 로 5개 기능이 모두 이전 대상**이 되어 순서 8–11 이 늘었습니다. 위치의 이유와 필요한 서버 주소는 §16. 순서 11 이 끝나면 `/legacy` 를 닫습니다.
- 순서 1–4 는 분석 서버 없이 끝까지 됩니다 → 노트북이 꺼져 있어도 쓸 수 있는 부분이 먼저 생깁니다.
- 순서 6 에서 O10 이 풀립니다: 새 분석 주소는 "찾기만" 하고 돌려주며, 등록은 화면이 3단계 확인 뒤에 합니다. 앱의 묶음 규칙(`group_plants`)은 그대로 부릅니다 (D29).
- **옛 화면에만 있고 시안에 없는 기능** — 화분 자리 지정, 선반 모서리 보정, 여러 장 원근 보정, 조명 배치 최적화, 잎 옮기기: **전부 새 화면으로 옮깁니다 (D47, §16).** 이 다섯은 시안에 화면이 없으므로 순서 8 전에 화면 설계(사양 + 시안)가 한 번 필요합니다.

### 7-2. 이전하는 동안 옛 화면과 새 화면이 함께 도는 방법

| 항목 | 계획 |
|---|---|
| 주소 | 새 화면 = Next.js (`/`). 옛 화면 = Next.js 의 **`/legacy/*` 를 FastAPI 로 넘김** (rewrites). 사용자는 한 주소만 봄 |
| 로그인 공유 | 같은 주소이므로 Supabase 세션 쿠키 하나를 같이 씀. `/legacy` 로 가는 요청은 Proxy 파일이 로그인 여부를 보고 토큰을 붙여 넘김 → 옛 화면 코드는 고치지 않음 |
| 옛 화면의 데이터 | **노트북 SQLite 시험 데이터 그대로** (D41). Supabase 와 섞이지 않음. 옛 화면은 사용자 구분이 없으므로 **허용된 UUID(소유자)만** 통과시키는 검사 하나 (환경 변수의 목록) |
| 배포 | 옛 화면은 **배포하지 않음** — 개발용 노트북에서만. 화면에 "이전 화면 (개발용)" 표시 |
| FastAPI 쪽 변경 | ① 토큰 확인 의존성 1개 ② 허용 출처(CORS) ③ **분석용 새 주소 묶음 `/v1/…`** — 사진(Storage 경로 또는 파일)을 받아 결과 JSON 을 돌려주고 전역 상태를 건드리지 않음. 기존 `/api/*` 48+3 개는 **그대로** (C33 "기존 기능 유지") |
| 새 주소가 감싸는 기존 코드 | 탐지·묶기 (`main.py` 의 `detect_boxes`, `group_plants`, `analyze_*`), `homefarm_ext.py` (작물·엔진·잎 편차), `APP\providers\`, `status.py` (알림), `phone_analysis.organ_pipeline.analyze` (이미 상태 없음). 전역 변수에 묶인 부분을 떼어 내는 데 얼마나 걸리는지는 Phase 3 첫 작업으로 조사 — 지금은 `main.py` 를 줄 단위로 다 읽지 않았습니다 |
| 끝 | 순서 11 (D47 의 다섯 기능) 까지 옮기면 `/legacy` 를 닫음. `/api/*` 와 그 테스트는 분석 코드의 회귀 테스트로 남음 |

**물주기 예정일 — 화면에서 계산 (D49).** `APP\watering.py` (191줄) 의 논리를 TypeScript 로 옮깁니다. 순서 3 (달력) 에서 만듭니다.

| 항목 | 내용 |
|---|---|
| 옮기는 함수 | `profile_interval`, `own_intervals`, `soil_of`, `plan_interval`, `recommend`, `upcoming` + 토마토 규칙 (`homefarm_ext.adjust_water`, `homefarm_ext.py:634–645`: `water_interval_days` 가 없으면 예정일 없음) + `soil_dry` 판정 (`main.py:2363–2380`) |
| 값 | 기본 프로필 (`DEFAULT_PROFILE`: 습생·거실, 달별 간격, `provisional: true`), 흙 보정 −1/0/+1, 범위 1–30일, 기본 3일. 코드에 숫자를 넣지 않고 **설정 JSON** 으로 (공통규약 3-c). `water_profile.json` 은 지금 없음 → 기본 프로필이 쓰이는 상태 그대로 |
| 표시 | 예정일 옆 **"잠정 프로필"** 그대로. 근거 글 (`basis`) 도 같은 문장 |
| 같음을 확인하는 테스트 | ① 파이썬 스크립트가 **진짜 `watering.py` 를 불러** 입력 → 출력 표 (JSON) 를 만듦: 달 1–12 × 흙 3종 × 기록 모양 (없음 / 1개 / 여러 개 / 같은 날 중복 / 30일 넘는 공백 / 깨진 날짜) × 오늘 날짜 (예정 전·당일·지남·월말·연말) + `test_watering.py` 의 22 사례 + 토마토 ② TypeScript 테스트가 같은 입력으로 계산해 **모든 칸이 같은지** 비교 ③ 표 파일에는 만든 `watering.py` 의 sha256 을 적어, 파이썬이 바뀌면 표를 다시 만들라는 실패가 나게 함 |
| 다르게 나오기 쉬운 곳 | 파이썬 `round()` 는 .5 를 짝수 쪽으로 (2.5 → 2), JavaScript `Math.round` 는 올림 (3) → 같은 규칙으로 직접 구현. 날짜는 시각 없는 **날짜끼리만** 계산 (시간대 때문에 하루 밀리지 않게), "오늘" 은 사용자 기기의 날짜. 중앙값 (`statistics.median`), 소수 한 자리 반올림 |
| 서버 쪽 | `watering.py` 는 **고치지 않고 그대로** — 옛 화면과 테스트가 계속 씀 |

### 7-3. 분석 서버 — 개발 중에는 노트북 (D42)

**화면이 노트북 서버에 닿는 방법**

| 안 | 내용 | 장단점 |
|---|---|---|
| **(a) 추천 — 평소** 화면도 노트북에서 | `localhost:3000` (Next.js) → `127.0.0.1:8456` (FastAPI). DB·Storage·로그인은 Supabase (인터넷). 카카오 → Supabase 콜백 → `http://localhost:3000` 은 Redirect URLs 에 넣으면 됨 [S3] | 밖으로 여는 것이 없음. 설치할 것 없음. **폰으로는 못 봄** |
| **(b) 추천 — 폰 시험할 때만** Vercel 화면 + 임시 터널 | 화면은 Vercel 미리보기 (HTTPS). 노트북 FastAPI 를 Cloudflare Quick Tunnel 로 엶: 계정·도메인 없이 됨, **주소가 켤 때마다 바뀜**, 주소를 아는 누구나 접근 가능, 동시 요청 200, 가동 보장 없음, "시험·개발용" [C1] | 폰·PWA·카카오 로그인을 실제 조건으로 시험. 대신 `cloudflared` 설치 필요 (승인 사항), 주소가 바뀌므로 화면에 "분석 서버 주소" 개발용 입력 칸이 필요. **토큰 확인이 켜져 있어야만** 엶 |
| (c) 고정 터널 | Cloudflare 계정 + 도메인으로 고정 주소 | 주소가 안 바뀜. 계정·도메인이 필요 — 배포 도메인을 살 때 같이 검토 |
| (d) 집 Wi-Fi 로 폰에서 노트북 화면 | `http://192.168.x.x:3000` | HTTPS 가 아니라 설치·서비스 워커·공유가 안 됨. D23 (Wi-Fi + PIN) 의 자리였으나 로그인이 생겨 PIN 은 필요 없어짐 (§10) |

**정해짐 (D50): 폰 시험할 때만 Quick Tunnel.** `cloudflared` 설치는 그 단계 (1-C 의 폰 확인) 가 시작될 때 하는 것으로 승인됨. 지킬 것:

- 터널은 폰 시험을 하는 동안만 켜고, 끝나면 끕니다. 켜 둔 채로 두지 않습니다. 시험 보고에 "터널 껐음" 을 적습니다.
- 터널 주소는 **커밋되는 파일에 쓰지 않습니다.** 화면의 개발용 "분석 서버 주소" 칸에 그때그때 넣고 (브라우저에만 저장), FastAPI 의 허용 출처는 환경 변수로 받습니다. 문서·LOG 에도 주소를 적지 않습니다.
- 터널을 열기 전에 토큰 확인이 켜져 있는지 테스트로 확인합니다 (주소를 아는 누구나 닿을 수 있음 [C1]). 옛 화면 주소 (`/api/*`) 는 터널로 내보내지 않도록 `/v1` 만 통과시키는 방법을 1-C 에서 정합니다.

**노트북이 꺼져 있을 때**

- 화면은 분석 화면을 열 때 서버 상태 주소를 짧은 제한 시간으로 한 번 부릅니다.
- 안 닿으면: **"분석 서버에 연결할 수 없어요 — 기록은 저장됩니다"**. 사진은 Storage 에 올라가고 기록은 저장되며, 그 사진에는 "분석 대기" 표시와 **"분석 다시 시도"** 버튼이 붙습니다. 자동 대기열은 만들지 않습니다 (CPU 서버로 옮긴 뒤 필요하면).
- 순서 1–4 의 화면은 영향이 없습니다.

**CPU 서버로 옮길 때 바뀌는 것**

| 항목 | 노트북 | CPU 서버 |
|---|---|---|
| 주소 | `127.0.0.1:8456` / 임시 터널 | 고정 HTTPS 도메인 (앞단 프록시), 화면 설정값 하나만 바꿈 |
| 실행 | `start_homefarm*.bat`, Windows venv | Linux, 컨테이너 또는 서비스. `.bat` 대신 시작 스크립트, `--proxy-headers` |
| 코드 위치 | `HOMEFARM_C_ROOT` 로 OneDrive 안 `C\` 를 가리킴 | `phone_analysis` 와 `models/registry.json`·가중치(`C\models\` 714 MB + SAM)를 서버에 배치. 가중치 sha256 확인은 그대로 |
| 키 | 터미널에서 넣는 환경 변수 | 서버 환경 변수 (Roboflow 키, Supabase 주소). 파일에 쓰지 않음 |
| 메모리·시간 | v14 2.5 s, SAM +1.5 GB | RAM 여유를 보고 프로세스 수 1개부터. 분석 함수가 요청을 막는 동안 다른 요청이 기다림 → 긴 분석은 "요청 → 결과 조회" 방식 |
| 허용 출처 | `localhost:3000` | 운영 도메인만 |
| 옛 화면·SQLite | 있음 | **가져가지 않음** |
| GPU | — | 계획에 없음 (D42). v14 는 CPU 로 돕니다 |

### 7-4. 3D 보기 (three.js)

| 안 | 내용 | 장단점 |
|---|---|---|
| **(a) 추천** 시안의 `viewer3d.js` 를 그대로 가져와 브라우저 전용 컴포넌트로 감쌈 | r128 파일 2개(`mockup\vendor\`)를 정적 파일로 두고 3D 탭을 열 때만 불러옴. 서버 렌더링 끔 | 다시 쓰는 코드가 거의 없음. 이미 터치·성능 규칙이 들어 있음. 타입 검사는 얇은 선언만 |
| (b) npm 의 `three` 최신판으로 옮김 | import 방식·색 처리 등 r128 이후 바뀐 API 를 고침 | 타입·번들 관리가 깔끔. 그림이 달라질 수 있어 화면 사진을 다시 맞춰야 함. (a) 뒤에 따로 해도 됨 |
| (c) React 용 3D 라이브러리로 다시 씀 | 선언형 | 399줄을 새로 씀. 지금 얻는 것이 없음 |

실제 데이터 연결은 `20_ui_spec.md` §5 마지막 줄 그대로 (위치 = `pots` 또는 `pos/x/z`, 크기 = `canopy_cm`, 잎 수, 화방 수).

### 7-5. API 를 계속 지키는 테스트

| 테스트 | 지금 | 계획 |
|---|---|---|
| 앱 `test_*.py` 루프 (`APP\`) | 511 통과 + 기존 leafcolor 실패 3 (`LOG.md:226`) | **매 단계 끝에 그대로 돌림.** 새 실패가 하나라도 생기면 멈춤. 기존 3개는 고치지 않음 (C 규칙) |
| `C\` pytest | 243 | 같음 (`phone_analysis` 는 고치지 않음) |
| `D\auth\tests` | 22 | 기준선에서 뺌 (§4-6) |
| 새로: 토큰 확인 | — | 토큰 없음 / 서명 틀림 / 만료 / 정상. 옛 주소는 허용 UUID 만 |
| 새로: `/v1` 분석 주소 | — | 같은 사진에 대해 옛 주소와 **같은 값**이 나오는지 (전역 상태가 바뀌지 않는지 포함) |
| 새로: RLS | — | 시험 사용자 2명: A 가 만든 온실·식물·사진을 B 가 읽기·고치기·지우기·서명 주소 만들기 전부 실패 |
| 새로: 화면 | — | 타입 검사·빌드, 주요 흐름 몇 개. 도구는 구현 단계에서 제안 |

### 7-6. 대략의 크기와 위험

| 덩어리 | 새로 쓰는 것 | 유지하는 것 | 위험 |
|---|---|---|---|
| 새 화면 | 시안 약 20개 화면 (`mockup\app.js` 694줄 + `style.css` 262줄 분량의 구조를 컴포넌트로) | 화면 설계·문구·"근거 보기" 규칙 (`20_ui_spec.md`) | 낮음 — 설계가 있음 |
| DB·RLS | 표 13개 안팎 + 정책 | D 의 표 설계 | 중간 — RLS 실수는 남의 기록이 보이는 사고. 2인 시험으로 막음 |
| 로그인 | 설정 + 화면 몇 개 | — | 중간 — 설치된 iOS 앱에서의 리다이렉트 (§5-12) |
| 분석 연결 | `/v1` 주소 묶음, 토큰 확인 | 분석 코드·모델·테스트 전부 | **높음 — 전역 상태에서 분석 함수를 떼어 내는 양을 아직 모름** |
| 3D | 감싸는 컴포넌트 | `viewer3d.js` | 낮음 |
| 옛 화면 | 없음 | 113 KB 한 파일 그대로 | 낮음 (개발용으로만) |

기준 §2 "불필요한 프레임워크 변경이나 전체 재작성은 지양" 과의 관계: 화면은 새로 쓰지만 (D39 로 정함) 서버·분석·모델·테스트는 그대로입니다.

---

## 8. 단계별 구현 · 검증 계획

각 단계 끝에서 **멈추고 보고**합니다. 매 단계 공통 확인: 앱 테스트 루프 511 + 3, `C\` pytest 243, 키·비밀값이 파일에 없는지.

| 기준 Phase | 내용 | 멈추는 곳에서 확인하는 것 |
|---|---|---|
| **1. Infrastructure** | | |
| 1-A | 소유자 준비 (§17). **먼저 OneDrive 시험 3가지 (§14-3) — 통과해야 다음으로.** 그 뒤 git 저장소 (`homefarm.D\`), Next.js 뼈대 (`web\`: TypeScript, Tailwind, shadcn/ui), 환경 변수 틀, 화면 이름 CLEVER-GREEN | OneDrive 시험 결과표, 빌드·타입 검사 통과, 노트북에서 빈 화면이 뜸, GitHub 에 올라간 파일 목록에 `node_modules`·`.next`·`.env*` 없음 |
| 1-B | 스키마 + RLS + Storage 정책을 **마이그레이션 SQL 파일**로 (`supabase\migrations\`, 대시보드에서 손으로 만들지 않음). dev 에 적용 → 확인 → prod 에 같은 파일 적용 (§15) | dev 에서 시험 사용자 2명 RLS 검사 (§7-5), 표·정책 목록을 문서와 대조, prod 의 적용 목록이 dev 와 같음 |
| 1-C | 카카오 로그인 (Supabase), 세션 갱신 Proxy, FastAPI 토큰 확인 + 허용 출처 | 노트북 브라우저에서 로그인·로그아웃·만료 뒤 갱신. FastAPI 토큰 테스트 4종. **폰 한 번** (Vercel 미리보기 + iOS Safari·Android Chrome, 홈 화면에 추가한 상태에서 로그인이 돌아오는지) |
| 1-D | 공통 화면: 로그인, 홈, 아래 탭, 설정, 반응형 틀. `/legacy` 연결 | 390 px · 태블릿 · PC 폭 화면 사진, 옛 화면이 `/legacy` 에서 그대로 동작 |
| **2. Core** | 순서 1–4 (온실, 식물·사진, 달력·기록, 자재) | 화면마다 만들기·고치기·지우기, 두 사용자 분리, 폰에서 사진 찍어 올리기 (크기·방향·위치 정보 제거), 노트북을 끈 채로 전부 동작 |
| **3. Intelligence** | 3-A: 분석 함수 분리 조사 → `/v1` 주소 → 순서 5 (분석)·6 (식물장 스캔), 상태 알림, 이력 보기. 3-B: 3D (순서 7). **3-B2: 옛 화면 기능 5개 (순서 8–11, §16) — 화면 설계 먼저, 끝나면 `/legacy` 닫기.** 3-C: **Agent · MCP 는 설계 문서부터** (지금 아무것도 없음 — 따로 지시) | 옛 주소와 같은 값, "근거 보기"·"잠정 프로필"·"사진 분석 모델 없음" 문구가 규칙대로, 노트북을 끄면 안내 문구 + 기록 저장 + 다시 시도, 식물장 스캔 확인 후 등록 |
| **4. Monetization** | **보류 (D38).** `entitlements` 표 자리만 1-B 에 "나중" 으로 표시. 한도 검사 없음 | — |
| **5. PWA · 배포** | manifest·아이콘, 서비스 워커 (정적 파일만 캐시), 설치 안내 (iOS 는 직접 안내), 오프라인 임시 기록 (IndexedDB), 푸시 (선택), 분석 서버를 CPU 서버로 (§7-3), 운영 도메인, 약관·개인정보 처리방침 게시, 카카오 버튼 공식 디자인 | Windows Chrome·Edge / Android Chrome / iOS Safari (홈 화면) / macOS 각각: 설치, 로그인 유지, 오프라인에서 기록 쓰고 다시 연결 뒤 올라감, 로그아웃 뒤 캐시에 남은 것 없음, 탈퇴 → 표·사진·카카오 연결이 지워짐 |

기준 §4.1 의 "초기부터 고려" 항목 (반응형, 터치, 카메라, 이미지 압축, 프런트·백 분리, HTTPS, 세션 유지, 연결 실패 처리, Safe Area) 은 Phase 5 로 미루지 않고 1-D 와 2 에 들어 있습니다.

### 8-1. 기존 데이터 (D41)

**이전하지 않습니다.** 지금의 SQLite 기록과 사진 (`C\app_data\farm.db`, `C\app_data\photos\`, 시험 식물 2개 — `00_survey.md` §4) 은 시험 데이터이며 노트북에 **그대로 둡니다. 지우지 않고 고치지 않습니다.** 옛 화면(`/legacy`)이 계속 이것을 씁니다.

### 8-2. 백업 (D10 은 어떻게 되나)

- Supabase 무료 플랜에는 **자동 백업이 없고**, 백업 파일을 내려받을 수도 없습니다 [S9][S11].
- 제안: D10 의 뜻 ("손으로 넣은 기록은 JSON + CSV 로도 남긴다") 을 유지 — ① 설정의 **"내 기록 내보내기"** (본인 기록을 JSON + CSV 로, 순서 8) ② 소유자용: 노트북에서 돌리는 내보내기 스크립트가 `homefarm.D/backups/` 에 씀 (전체, 주기는 손으로). 사진은 용량 때문에 목록(경로·sha256)만.
- 옛 `farm-backup-*.json` (version 1) 복원 기능은 새 화면으로 가져가지 않습니다 (이전이 없으므로).
- D10 의 "측정값은 CSV 가 원본" 은 `phone_analysis` 를 따로 돌릴 때의 규칙으로 C 에 그대로 남고, 서비스에서는 `observations` 가 원본이 됩니다 — D10 과 달라지는 점이라 §10 에 적었습니다.

---

## 9. 비용 · 계정

### 9-1. 소유자가 만들 계정

| 계정 | 언제 | 무엇에 |
|---|---|---|
| **Supabase** | 1-A | DB, 로그인, 사진 저장. **프로젝트 2개 (개발·운영), 서울 리전 (D46, §15)** |
| **Kakao Developers** | 이름이 정해졌으므로 지금 가능 (쓰는 것은 1-C) | 카카오 로그인 앱 "CLEVER-GREEN". 동의항목은 닉네임만 (D43) |
| **GitHub** | 1-A | 비공개 저장소 (백업, D45). Vercel 이 여기서 배포 |
| **Vercel** | 1-C (폰 시험) | 화면 배포 |
| 서버 (CPU) | Phase 5 | 분석 서버. 지금은 만들지 않음 (D42) |
| 도메인 | Phase 5 | 운영 주소. 지금은 필요 없음 |

### 9-2. 무료 한도 (2026-12-04 공식 페이지)

| 서비스 | 한도 | 우리에게 뜻하는 것 |
|---|---|---|
| Supabase Free | DB 500 MB, 파일 저장 1 GB, 파일 하나 최대 50 MB, 전송 5 GB, 월 활성 사용자 50,000, 활성 프로젝트 2개, 소셜 로그인 포함 [S9][S10] | **사진이 먼저 찹니다.** 원본 그대로면 장당 1.6–3.2 MB → 300–600장. 줄여 올리면 몇 배. 사용자가 늘면 Pro |
| Supabase Free | **1주일 활동이 없으면 프로젝트가 멈춤**, 자동 백업 없음, 그림 변환 없음 [S9][S11] | 개발을 쉬면 다시 켜야 함. 백업은 §8-2 |
| Supabase Pro | 월 $25 부터: 디스크 8 GB, 저장 100 GB, 전송 250 GB, 7일 백업 [S9] | 실사용자를 받기 전에 전환 권장 (백업 때문에) |
| Vercel Hobby | 전송 월 100 GB, 함수 호출 100만, 하루 배포 100, 그림 최적화 월 5,000 [V1][V2] | 개발·시험에는 충분 |
| Vercel Hobby | **상업적 사용 가능 여부는 읽은 페이지에 문장이 없었습니다** (약관 페이지는 읽지 않음) | **유료화·공개 전에 약관 확인 필요.** Pro 는 사용자당 월 $20 [V1] |
| Kakao | 전체 API 월 300만 건 무료. 로그인 토큰 발급은 사용자 1명당 10분에 20개 [K7] | 걸릴 일 없음 |
| Cloudflare Quick Tunnel | 계정 없이, 동시 요청 200, 보장 없음, 시험용 [C1] | 폰 시험 때만 |

### 9-3. 개인정보

사진과 기록이 **노트북을 떠나 Supabase 로 갑니다.** 지금까지의 전제 (D3·D6, "Pi·노트북 밖으로 안 나감") 와 달라지는 가장 큰 점입니다.

| 문서·정책 | 담아야 할 것 |
|---|---|
| 개인정보 처리방침 (기준 §5.1, 카카오 심사 기준 [K2]) | 수집 항목 (카카오 회원번호·닉네임, (b) 면 이메일, 올린 사진, 재배 기록), **항목별 목적과 필수/선택**, 보관 기간, 처리 위탁·**국외 이전** (Supabase 리전을 어디로 고르느냐에 따라 — Q4; 화면 배포처도 해당), 파기 방법, 문의처 |
| 사진 | 올리기 전에 위치 정보를 뺌 (§6-4). 사진에 사람·집 안이 찍힐 수 있다는 안내 한 줄 |
| 서비스 약관 | 분석 결과는 진단이 아님 (D16 의 "~일 수 있음"), 무료·유료 범위는 결제 연결 때 |
| 탈퇴 정책 (기준 §5.4) | 제안: **탈퇴 즉시 전부 삭제** (표·사진·카카오 연결 끊기, §4-7). 유예 기간을 둘지는 Q6 |
| 커뮤니티 (D31) | 공유는 사용자가 직접 고른 것만 — 지금과 같음 |

---

## 10. 이전 결정과 달라지는 곳 (고르지 않고 적음)

| 이전 결정 | 지금 | 상태 |
|---|---|---|
| D2 (SQLite 하나), D3 (노트북), D6 (DB 위치) | "현재 상태" 가 됨. 목표는 Supabase | D34 로 정리됨 |
| D1·D9 (앱을 `homefarm.D/app/` 으로 복사) | 코드는 `homefarm.D\` 안 (D45). 화면은 `web\`. 분석 서버 (앱) 를 **언제** `app\` 으로 복사할지는 아직 열림 — C 에서 앱 작업이 계속되고 있음 (C40–C45, 2026-12-04 까지) | **열림 (§11 N2)** |
| D10 (손 기록은 SQLite 가 원본, 백업 때 CSV) | 원본은 PostgreSQL. CSV 내보내기를 유지하자는 제안 (§8-2) | **확인 필요 (Q7)** |
| D18·D33 (자체 로그인 모듈) | 보류 | D36 |
| D21 (온실을 자유롭게 더함) ↔ 기준 §6 (기본 3개 무료) | 한도 검사 없음 | D38 로 정리됨 (나중) |
| D22 (설정에 백업·복원·가져오기 상태·`phone_analysis` 표) | 복원(version 1)·가져오기 상태·`imp_c_*` 표 보기는 대상이 없어짐. 남는 것은 "내보내기", 로그인 줄, 작물 목록 | **확인 필요 (Q7)** |
| D23 (폰 시험 = 집 Wi-Fi + PIN) | 로그인이 생기고 HTTPS 가 필요해져 Vercel 미리보기 + 터널이 대신함 (§7-3). PIN 은 만들 필요가 없어짐 | **확인 필요** — D23 을 접을지 |
| D25 (구조 (a): 기존 키 = 기본 온실, `gh:<id>:` 접두어) | 빈 DB 로 시작하므로 "기본 온실" 이 필요 없음. 온실별 값은 `workbenches` 의 열로. 삭제 규칙·빛 "둘 다" 는 그대로 | 구조만 바뀜 |
| D32 옛 문장 "어떤 글자를 보일지 제안" | "온실" 로 정해짐 | D40 |
| 시안의 앱 이름 "홈팜", 해시태그 `#홈팜…` (D31) | 사용자에게 보이는 이름은 **CLEVER-GREEN** (D44). 사양 `20_ui_spec.md` §14 를 고침. 시안 파일 (`mockup\`) 의 글자는 코드를 고치지 않는 단계라 그대로 — 새 화면을 만들 때 바뀜. 해시태그·Instagram 계정 이름은 §11 N4 | D44 |
| 시안의 카카오 버튼 (노란 바탕 + 글자) | 공식 가이드는 심볼 필수 [K5] | 배포 전 교체 (12-03 문서에도 적혀 있던 일) |
| D11 (C 먼저, A 는 나중) | 그대로. 기준 §4.3 의 블루투스·센서는 A·CLEVER-FARM 기기 단계 | 유지 |
| D13–D17, D19, D20, D24, D26–D29 | 기준과 충돌 없음 | 유지 |
| C 의 규칙 (보정 없는 색, 픽셀 단위, 공개 모델 출력은 제안, 표시 문구) | 그대로 화면에 전달 | 유지 |

---

## 11. 소유자가 정할 것

프런트엔드·화면 글자·데이터 이전·분석 서버 위치는 이미 정해져 다시 묻지 않습니다 (D39–D42).

### 11-0. rev 2 상태 — 답이 온 것과 남은 것

| 질문 | 상태 |
|---|---|
| Q1 이메일 | **D43** 이메일 없이 시작 (§4-5) |
| Q2 이름 | **D44** CLEVER-GREEN |
| Q3 코드 위치 | **D45** `homefarm.D\` 안 (§14) |
| Q4 Supabase | **D46** 처음부터 2개, 서울 (§15) |
| Q5 옛 화면 기능 | **D47** 5개 전부 이전 (§16) |
| Q6 탈퇴 | **D48** 즉시 전부 삭제 (§4-7) |
| Q8 물주기 계산 | **D49** 화면에서 (§7-2) |
| Q9 터널 | **D50** 폰 시험 때만 (§7-3) |
| **Q7 백업** | **열림.** §8-2 제안 (내 기록 내보내기 + 소유자용 전체 내보내기 스크립트) / 다른 방식. D48 로 더해진 점: 전체 내보내기 파일에 **탈퇴한 사람의 기록이 남습니다.** 선택지 — (추천) 전체 내보내기는 만들지 않고 "내 기록 내보내기" 만 + 운영은 Supabase Pro 의 백업에 맡김 / 전체 내보내기를 하되 보관 기간을 정하고 처리방침에 적음 |
| **Q10 계정** | **열림 (확인만).** 순서: Supabase·GitHub → Kakao Developers (이름이 정해져 지금 가능) → Vercel (폰 시험 전). 키는 채팅·파일에 적지 않음 |

**D45·D47 로 새로 생긴 질문**

| # | 질문 | 선택지 (추천이 앞) |
|---|---|---|
| **N1** | 옛 화면의 다섯 기능은 **선반 60 × 40 cm, 자리 50칸 (A1–E10), 레일 조명 3개** 로 고정돼 있습니다 (`main.py:251–255`, `placement.py:32`). 새 온실은 크기와 빛을 사용자가 정합니다 (D21) | (a) 새 `/v1` 주소가 온실 크기를 입력으로 받도록 분석 서버의 계산 함수에 크기 인자를 더함 — 기존 `/api/*` 는 기본값 60 × 40 그대로라 기존 테스트 유지. 고칠 양은 3-A 조사에서 잼 / (b) 이 기능들은 크기를 60 × 40 으로 둔 온실에서만 켬 / (c) 자리 칸을 없애고 cm 좌표만. 조명은: 인공광·둘 다 온실에서만 메뉴를 보이고 3개 고정 유지 (추천) / 개수를 바꿀 수 있게 |
| **N2** | 분석 서버 (앱) 코드를 **언제** `homefarm.D\app\` 으로 복사하나 (D9). C 에서 앱이 오늘도 바뀌고 있음 | (a) Phase 3-A 시작 때 (그때까지 C 의 것을 그대로 부르고, Phase 1 의 토큰 확인은 D 쪽 새 파일로 만들어 C 앱에 얹지 않음 — 1-C 의 FastAPI 확인은 작은 시험 서버로) / (b) 지금 복사하고 C 쪽 앱을 동결 / (c) 복사하지 않고 C 에 둔 채 D 의 저장소는 화면·DB 만 |
| **N3** | 카카오 앱을 개발·운영으로 나눌까 | (a) 지금은 앱 하나 "CLEVER-GREEN" 에 두 Supabase 콜백을 모두 등록, 실사용자를 받기 전 (Phase 5) 에 나눌지 다시 정함 / (b) 처음부터 둘 ("CLEVER-GREEN (개발)" 따로). 나누는 이유: 어드민 키 하나가 그 앱의 모든 사용자를 연결 끊을 수 있음 |
| **N4** | 해시태그 `#홈팜`, `#홈팜자랑`·`#홈팜질문`·`#홈팜판매` 와 "홈팜 계정 피드" (D31) 도 CLEVER-GREEN 으로 바꾸나 | 커뮤니티 연결 (배포 때) 전에만 정하면 됨. 지금은 그대로 둠 |
| **N5** | 화분 자리를 다시 지정하면 옛 앱은 그 자리 밖의 식물을 **묻지 않고 지웁니다** (`_drop_orphans`, `main.py:1801, 1981`). 새 화면에서는 | (a) "자리 밖 식물 N개를 지울까요?" 확인 뒤 / (b) 옛 동작 그대로 |
| **N6** | GitHub 비공개 저장소에 `homefarm.D\` 의 지금 내용 (문서, 지시서, 시안의 사진 5장·그림 4장, `auth\`, 2 MB gif) 을 모두 올리나 | (a) 모두 (비공개이므로) / (b) 사진·gif 는 빼고 |

아래 표는 rev 1 의 원래 질문입니다 (기록).

| # | 질문 | 선택지 (추천이 앞) |
|---|---|---|
| **Q1** | 카카오 이메일 (D37) | (a) 이메일 없이 시작, 필요해지면 (b) 로 / (b) 처음부터 개인 개발자 비즈 앱 전환 후 이메일. 차이는 §4-5. 결제를 붙일 때 영수증·연락처가 필요해질 수 있음 |
| **Q2** | 서비스 이름 (화면·카카오 동의 화면·해시태그) | "CLEVER-GREEN" 으로 통일 / "홈팜" 유지 / 화면은 다른 한글 이름. 카카오 앱 이름은 사용자에게 보이므로 1-C 전에 필요 |
| **Q3** | 코드 저장소와 위치 | (a) 새 GitHub 비공개 저장소 하나, **OneDrive 밖** (예: `C:\dev\clever-green\`) 에 화면 + 분석 서버 코드를 함께, 문서는 `homefarm.D\docs` 에 계속 / (b) `homefarm.D\` 안에 둠 — Node 패키지 폴더가 OneDrive 동기화를 무겁게 하고 충돌 위험 / (c) 화면만 새 저장소, 분석 서버는 `C\` 에 둔 채 부름 |
| **Q4** | Supabase 프로젝트 | 리전: 서울 (가까움; 국외 이전 문구가 단순해질 수 있음 — 대시보드에서 선택 가능 여부 확인) / 다른 곳. 개수: 지금은 1개, 실사용자를 받기 전에 운영용 추가 / 처음부터 개발·운영 2개 (무료 한도가 2개) |
| **Q5** | 옛 화면에만 있는 기능 (화분 자리 지정, 선반 보정, 여러 장 원근 보정, 조명 배치 최적화, 잎 옮기기) | 지금은 옛 화면에 두고 Phase 3 끝에 하나씩 정함 / 전부 이전 / 이전하지 않음 |
| **Q6** | 탈퇴 | 즉시 전부 삭제 / 며칠 유예 뒤 삭제 |
| **Q7** | 백업 | §8-2 제안대로 (내 기록 내보내기 + 소유자용 내보내기 스크립트, D22 의 복원·가져오기 화면은 뺌) / 다른 방식 |
| **Q8** | 물주기 예정일 계산 위치 (§7-2) | 화면으로 옮김 (꺼져 있어도 보임) / 서버에 둠 |
| **Q9** | 폰 시험용 터널 (§7-3 (b)) | Quick Tunnel 을 폰 시험 때만 (`cloudflared` 설치 승인 필요) / 터널 없이 Phase 5 서버가 생길 때까지 분석은 노트북 화면에서만 시험 |
| **Q10** | 계정 만들기 (§9-1) | Supabase·GitHub 는 1-A 전에, Kakao Developers 는 Q2 뒤에, Vercel 은 1-C 전에. 만든 뒤 키는 채팅·파일에 적지 않고 각 대시보드·환경 변수에만 |

---

## 12. 출처 (2026-12-04 에 읽음)

| 표시 | 주소 |
|---|---|
| S1 | https://supabase.com/docs/guides/auth/social-sign-in/auth-kakao |
| S2 | https://supabase.com/docs/guides/auth/jwts , https://supabase.com/docs/guides/auth/signing-keys |
| S3 | https://supabase.com/docs/guides/auth/redirect-urls |
| S4 | https://supabase.com/docs/guides/auth/server-side/nextjs |
| S5 | https://supabase.com/docs/guides/auth/sessions |
| S7 | https://supabase.com/docs/guides/storage/security/access-control |
| S8 | https://supabase.com/docs/guides/auth/managing-user-data |
| S9 | https://supabase.com/pricing , https://supabase.com/docs/guides/platform/billing-on-supabase |
| S10 | https://supabase.com/docs/guides/storage/uploads/file-limits |
| S11 | https://supabase.com/docs/guides/platform/going-into-prod |
| K1 | https://developers.kakao.com/docs/ko/kakaologin/common |
| K2 | https://developers.kakao.com/docs/ko/kakaologin/prerequisite |
| K3 | https://developers.kakao.com/docs/ko/kakaologin/rest-api |
| K4 | https://developers.kakao.com/docs/ko/kakaologin/utilize |
| K5 | https://developers.kakao.com/docs/ko/kakaologin/design-guide |
| K6 | https://developers.kakao.com/docs/ko/app-setting/app |
| K7 | https://developers.kakao.com/docs/ko/getting-started/quota |
| N1 | https://nextjs.org/docs/app/guides/progressive-web-apps , https://nextjs.org/docs/app/getting-started/installation (Node.js 최소 20.9) |
| M1 | https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable , …/Guides/Installing |
| M3 | https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Attributes/capture |
| M4 | https://developer.mozilla.org/en-US/docs/Web/API/Background_Synchronization_API |
| M5 | https://developer.mozilla.org/en-US/docs/Web/API/Storage_API/Storage_quotas_and_eviction_criteria |
| M6 | https://developer.mozilla.org/en-US/docs/Web/API/Navigator/share , …/Navigator/canShare |
| W1 | https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/ |
| V1 | https://vercel.com/pricing , https://vercel.com/docs/plans/hobby |
| V2 | https://vercel.com/docs/limits |
| C1 | https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/ |
| S12 | https://supabase.com/docs/guides/auth/social-login ("Provider tokens are intentionally not stored in your project's database.") |
| S13 | https://supabase.com/docs/guides/auth/identities |
| S14 | https://supabase.com/docs/guides/storage/management/delete-objects |
| S15 | https://supabase.com/docs/reference/javascript/auth-admin-deleteuser |
| S16 | https://supabase.com/docs/guides/platform/regions |
| S17 | https://supabase.com/docs/guides/local-development/cli/getting-started |
| S18 | https://supabase.com/docs/guides/deployment/managing-environments |
| S19 | https://supabase.com/docs/guides/deployment/database-migrations |
| S20 | https://supabase.com/docs/guides/api/api-keys |
| O1 | https://support.microsoft.com/en-us/office/restrictions-and-limitations-in-onedrive-and-sharepoint-64883a5d-228e-48f5-b3d2-eb39e07630fa |
| O2 | https://support.microsoft.com/en-us/office/choose-which-onedrive-folders-to-sync-to-your-computer-98b8b011-8b94-419b-aa95-a14ff2415e85 |
| O3 | https://support.microsoft.com/en-us/office/how-to-pause-and-resume-sync-in-onedrive-2152bfa4-a2a5-4d3a-ace8-92912fb4421e |
| O4 | https://learn.microsoft.com/en-us/sharepoint/use-group-policy |
| P1 | https://docs.npmjs.com/cli/v11/configuring-npm/folders |
| P2 | https://pnpm.io/settings/node-modules , https://pnpm.io/settings/store , https://pnpm.io/faq |
| N2 | https://nextjs.org/docs/app/api-reference/config/next-config-js/distDir |
| W2 | https://learn.microsoft.com/en-us/windows/win32/fileio/maximum-file-path-limitation |

카카오 문서 중 K1·K3·K4·K6 은 페이지가 길어 뒷부분은 요약으로만 읽혔습니다. 그 부분에 기댄 내용 (리다이렉트 URI 최대 개수·http/https 구분, 연결 끊기 API 의 호출 방법) 은 본문에 "확인 필요" 로 두었거나 쓰지 않았습니다.

## 13. 한계

- `APP\main.py` (3,157줄) 는 주소·전역 변수·저장 부분만 읽었습니다. 분석 함수를 전역 상태에서 떼어 내는 양은 재지 않았습니다 (§7-6 의 가장 큰 위험).
- `APP\watering.py`, `placement.py` 는 열어 보지 않았습니다 (이전 조사 문서의 줄 번호를 인용).
- 외부 문서는 하위 에이전트가 읽어 온 인용을 썼고, 제가 페이지를 직접 다시 열지는 않았습니다.
- Vercel Hobby 의 상업적 사용 조건, Supabase 토큰의 `aud`, 프로필 사진 동의 없이 로그인되는지, 설치된 iOS 웹앱에서의 카카오 로그인, iPhone HEIC 올리기는 확인하지 못했습니다.
- 크기는 화면 수·줄 수로만 적었고 기간은 추정하지 않았습니다.
- Agent · MCP 는 지금 코드가 전혀 없어 "설계부터" 라고만 적었습니다.
- 실제 계정이 없어 어떤 설정도 실제로 해 보지 않았습니다.
- (rev 2) §14 의 정션 방법은 **이 PC 에서 아직 시험하지 않았습니다.** 문서만으로는 된다고 말할 수 없어 1-A 의 첫 일로 두었습니다.
- (rev 2) §16 의 다섯 기능은 주소의 입력·출력과 함수 이름만 읽었습니다. 옛 화면의 조작 순서 (`static/index.html`) 는 읽지 않아 화면 설계는 따로 필요합니다.
- (rev 2) Supabase CLI 의 `db push` 가 Docker 없이 되는지, 미리 보기 옵션의 이름, 오래 멈춘 무료 프로젝트가 어떻게 되는지는 문서에서 문장으로 확인하지 못했습니다.

---

## 14. 코드 위치 — `homefarm.D\` 안 (D45)

> **rev 3 (2026-12-04, 1-A 실행 결과) — 아래 §14-2 의 추천안 (a) 는 이 PC 에서 불합격했습니다. 지금 배치는 §14-0 입니다.**

### 14-0. 실제 결과와 지금 배치 (D51, D52)

| 시험 | 결과 | 근거 |
|---|---|---|
| T1 (OneDrive ↔ 정션) | **하지 못함.** 이 PC 의 OneDrive 동기화 프로그램이 꺼져 있었고 (마지막 동기화 기록 2026-11-24 21:03), 소유자가 **계속 꺼 두기로** 함 (D51) | 프로세스 목록, `%LOCALAPPDATA%\Microsoft\OneDrive\logs\Personal` |
| T2 (git 내부 폴더를 밖에) | **합격.** `homefarm.D\.git` 은 한 줄짜리 파일, 내부는 `C:\homefarm_data\clever_green_dev\git` | `git status`·커밋 정상 |
| T3-가 (`node_modules` 정션) | **불합격.** npm 이 정션을 "폴더가 아닌 것" 으로 보고 **지운 뒤 진짜 폴더를 만듦** | npm 로그: `warn reify Removing non-directory …\web\node_modules`; 설치 뒤 정션 아님 |
| T3-나 (`.next` 정션) | **불합격.** 빌드가 실패: `Cannot find module 'next/dist/compiled/loader-runner'` — 빌드 조각이 정션의 진짜 경로 (`C:\homefarm_data\…`) 에서 실행되어 프로젝트의 패키지를 못 찾음. 정션을 없애고 보통 폴더로 두면 같은 코드가 빌드됨 | 빌드 출력 (Next.js 16.5.0, Turbopack) |
| 경로의 한글 | 문제 없음 (`작업물저장소\홈팜` 아래에서 설치·lint·빌드·실행 통과) | — |

**지금 배치:** `web\node_modules` (350 패키지, 파일 22,044개, 480 MB) 와 `web\.next` 는 **보통 폴더로 `homefarm.D\web\` 안에** 있습니다. git 내부 폴더만 밖에 있습니다. 시험용 정션과 대상 폴더는 지웠습니다.

**뜻하는 것**

- OneDrive 가 꺼져 있는 동안은 아무 문제가 없습니다.
- **OneDrive 를 다시 켜면** `node_modules`·`.next` 가 통째로 올라갑니다. npm·Next.js 로는 이것을 `homefarm.D\` 안에 둔 채 막을 방법을 찾지 못했습니다 (§14-1 의 "지원되는 방법 없음" + 위 불합격). **켜기 전에 알려 주세요** — 그때 고를 것: `web\` 을 OneDrive 밖으로 옮김 / pnpm 방식 (b) 을 시험 (단 `.next` 는 해결 안 됨) / 올라가는 것을 감수.
- **백업이 없습니다 (D51 + D52).** OneDrive 가 꺼져 있고 GitHub 에도 올리지 않으므로 `homefarm.D\` (그리고 11-24 이후의 `홈팜\` 전체 변경) 는 **이 노트북 디스크에만** 있습니다. git 기록도 같은 디스크입니다.
- **Vercel:** 계획은 GitHub 에서 배포하는 것이었습니다. GitHub 을 쓰지 않으면 1-C 의 폰 확인 때 다른 올리기 방법 (Vercel CLI 로 직접 올리기 등) 을 그 단계에서 확인해 제안합니다.

아래 §14-1 – §14-4 는 rev 2 의 제안 기록입니다.

### 14-1. 먼저 분명히 할 것

- **개인용 OneDrive 에서 "PC 에는 두고 올리지는 않는 하위 폴더" 를 만드는 지원되는 방법은 공식 문서에서 찾지 못했습니다.** "폴더 선택" 은 체크를 풀면 그 폴더를 **PC 에서 지웁니다** [O2]. 제외 목록 정책은 관리자용 그룹 정책이고 개인 계정에 적용되는지 문서에 없습니다 [O4]. 일시 중지는 2·8·24시간 뒤 자동으로 다시 시작합니다 [O3].
- npm 은 `node_modules` 를 프로젝트 밖에 두는 설정이 문서에 없습니다 [P1]. Next.js 의 빌드 폴더 (`.next`) 는 프로젝트 밖을 가리키면 오류로 거부합니다 [N2].
- 문서에 있는 것은 한 줄입니다: "OneDrive doesn't support syncing by using symbolic links or junction points." [O1] 이 문장은 네트워크 드라이브 항목 아래에 있고, **동기화 폴더 안에 있는 정션을 OneDrive 가 어떻게 다루는지 (건너뛰는지, 따라 들어가는지, 오류를 내는지) 는 적혀 있지 않습니다.**
- 그래서 아래 추천안은 **"될 것으로 보이지만 이 PC 에서 시험해야 아는 방법"** 입니다. 시험 (§14-3) 에 떨어지면 안전한 방법이 없는 것이므로 그대로 보고하고 질문을 다시 드립니다.
- OneDrive 가 `node_modules` 를 망가뜨린다는 문장은 공식 문서에 없습니다. 문서가 말하는 위험은 양입니다: 전체 30만 항목 이하 권장, 넘으면 성능 문제 [O1].

이 PC 에서 확인한 것 (읽기만): OneDrive 는 개인용 (`C:\Users\sho36\OneDrive`), 긴 경로 사용이 켜져 있음 (`LongPathsEnabled = 1`), `homefarm.D\` 까지 61자, git 2.56 있음, **Node.js·npm 은 설치돼 있지 않음**, C: 여유 329 GB, `C:\homefarm_data\` 있음 (OneDrive 밖).

### 14-2. 방법

| 안 | 내용 | 장단점 |
|---|---|---|
| **(a) 추천** 소스는 OneDrive 안, **무거운 세 폴더만 정션으로 밖에** | `homefarm.D\web\node_modules` → `C:\homefarm_data\clever_green_dev\node_modules`, `web\.next` → `…\next` 를 **디렉터리 정션** 으로. git 내부 폴더도 밖에: `git init --separate-git-dir C:\homefarm_data\clever_green_dev\git` (작업 폴더의 `.git` 은 한 줄짜리 파일이 됨) | 소스·문서는 지금처럼 OneDrive 로 동기화. 설치·빌드가 만드는 수만 개 파일과 git 의 잦은 쓰기가 OneDrive 를 건드리지 않음. 같은 C: 드라이브라 느려질 이유 없음. **조건: §14-3 의 시험 통과.** 밖의 폴더는 지워져도 다시 설치하면 되는 것뿐 (git 은 GitHub 가 백업) |
| (b) pnpm 의 가상 저장소를 밖으로 (`virtualStoreDir`, 전역 가상 저장소) [P2] | `node_modules` 안에는 링크만 남음. Windows 에서 pnpm 은 심볼릭 링크를 못 만들면 정션을 씀 [P2] | 결국 OneDrive 안에 정션이 **여러 개** 생김 — (a) 와 같은 미확인 동작에 더 많이 기댐. `.next` 는 해결 안 됨. (a) 가 통과하면 필요 없음 |
| (c) `node_modules` 없는 설치 (pnpm `nodeLinker: pnp`, Yarn PnP) [P2] | 폴더 자체가 안 생김 | Next.js 가 이 방식에서 도는지 읽은 문서에 없음. `.next` 는 해결 안 됨. 비추천 |
| (d) 그냥 OneDrive 안에 전부 두고 설치·빌드 때 동기화 일시 중지 | 설정 없음 | 중지가 풀리면 전부 올라감 (자동 재개 [O3]). 항목 수가 30만 권장선 쪽으로 늘고, 개발 서버가 `.next` 를 계속 고쳐 써서 동기화가 쉬지 않음. **비추천** |
| (e) `web\` 전체를 정션으로 밖에 | 경로만 `homefarm.D\web` | 소스가 OneDrive 로 백업되지 않음 → 사실상 "OneDrive 밖" (소유자가 고르지 않은 안). (a) 가 떨어졌을 때 다시 여쭐 후보 |

**(a) 의 배치**

```
homefarm.D\                     ← git 저장소 뿌리. .gitignore 는 여기 한 개
  .git                          ← 파일 한 줄 (gitdir: C:/homefarm_data/clever_green_dev/git)
  .gitignore
  web\                          ← Next.js (package.json)
    node_modules  ⇒ 정션 ⇒ C:\homefarm_data\clever_green_dev\node_modules
    .next         ⇒ 정션 ⇒ C:\homefarm_data\clever_green_dev\next
  supabase\migrations\          ← 스키마·RLS (§15)
  app\                          ← 분석 서버 (복사 시점은 N2)
  docs\  prompts\  mockup\  auth\
```

- **`.gitignore` 는 `homefarm.D\.gitignore` 하나.** 넣을 것: `node_modules` (끝에 `/` 없이 — 정션도 걸리게), `.next`, `.env*`, `backups/` (기록이 들어감), `*.db`, `__pycache__/`, 터널·로그 임시 파일. Vercel 은 저장소의 `web` 폴더를 뿌리로 지정 (1-C 에서 설정 확인).
- 정션을 다시 만드는 작은 스크립트 (`setup_dev_links.bat`) 를 저장소에 둡니다 — 비밀값 없음, 로컬 경로만.
- `web\.env.local` 에는 **공개해도 되는 값만** (Supabase 주소, publishable 키 [S20]). 이 파일은 OneDrive 로 올라가므로 비밀 키는 넣지 않습니다. 비밀 키가 필요한 시험은 터미널 환경 변수로 (지금 Roboflow 키와 같은 방식).

### 14-3. 이 PC 에서 확인하는 방법 (1-A 의 첫 일, 통과해야 설치로 넘어감)

| # | 시험 | 방법 | 통과 기준 |
|---|---|---|---|
| T1 | OneDrive 가 정션을 어떻게 다루나 (**설치 없이 가능**) | `homefarm.D\_od_test` 를 `C:\homefarm_data\_od_test_target\` 로 가는 정션으로 만들고 대상에 작은 파일 3개. 동기화가 "최신 상태" 가 될 때까지 기다린 뒤 ① 웹 (onedrive.live.com) 의 `homefarm.D` 에서 `_od_test` 를 봄 ② 트레이 아이콘의 오류·"동기화 문제" 목록 ③ 10분 뒤 대상 파일이 그대로인지. 끝나면 정션과 대상 삭제 | 웹에 대상 파일이 **없고** (폴더가 아예 없거나 비어 있음), 계속 남는 동기화 오류가 없고, 로컬 파일이 그대로 |
| T2 | git 내부 폴더를 밖에 | `git init --separate-git-dir …` 뒤 `git status`, 커밋 1개, `.git` 이 파일인지 | 정상 동작, OneDrive 안에 `.git` 폴더 없음 |
| T3 | npm 과 Next.js 가 정션 `node_modules`·`.next` 에서 도나 (Node 설치 뒤) | 뼈대에서 `npm install` → 정션이 **여전히 정션인지** (`fsutil reparsepoint query`) → `npm ci` 뒤 다시 → 개발 서버 실행·페이지 열림 → 빌드 → `.next` 정션이 그대로인지. 경로에 한글 (`작업물저장소\홈팜`) 이 있어도 되는지도 여기서 드러남 | 전부 성공하고 두 정션이 실제 폴더로 바뀌지 않음. Next.js 는 `.next` 를 "소유하고 가끔 내용을 지운다" [N2] — 정션 자체를 지우면 불합격 |
| T4 | 양 | 설치·빌드 뒤 OneDrive 웹에서 `web\` 아래에 `node_modules`·`.next` 내용이 없는지, 동기화 대기 수가 설치 중에 늘지 않는지 | 없음 |

- T1 이 불합격 → **안전한 방법이 없습니다.** 멈추고 보고합니다. 그때 여쭐 것: (e) 처럼 사실상 밖에 두기 / (d) 를 감수하기.
- T1 합격, T3 만 불합격 (도구가 정션을 싫어함) → (b) 를 같은 표로 시험. 그것도 안 되면 보고.

### 14-4. 소유자가 지켜볼 것

- **동기화 충돌 사본:** `web\` 안에 `파일이름-DESKTOP-….확장자` 같은 사본이 생기면 알려 주세요. 같은 파일을 두 창·두 기기에서 고칠 때 생깁니다 (`홈팜\CLAUDE.md` 의 규칙 그대로). `package-lock.json` 사본은 특히 바로 지워야 합니다.
- **다른 PC:** 정션과 밖의 폴더는 이 노트북에만 있습니다. 다른 PC 에서 OneDrive 로 `homefarm.D` 를 열면 `node_modules` 가 없으니 스크립트로 정션을 만들고 다시 설치해야 합니다. git 기록은 GitHub 에서 받습니다 (다른 PC 에서 OneDrive 사본에 그대로 `git` 을 쓰면 `.git` 파일이 없는 경로를 가리켜 실패 — 정상).
- **느린 설치:** 이 배치에서는 생기지 않아야 합니다. 설치 중 OneDrive 아이콘이 계속 도는 것이 보이면 T4 가 깨진 것이니 멈춥니다.
- **OneDrive 항목 수:** 지금 `홈팜\` 은 사진·크롭이 많습니다 (`C\data` 4.81 GB, 크롭 2,034개 등, `00_survey.md` §11). 30만 권장선 [O1] 과의 거리는 OneDrive 설정 화면의 항목 수로 한 번 확인해 주세요.
- **백업:** 소스는 OneDrive + GitHub 두 곳. `C:\homefarm_data\clever_green_dev\` 는 백업 대상이 아닙니다.

---

## 15. Supabase 프로젝트 2개 (D46)

> **rev 4 (2026-12-04, 1-B 실행 결과, D53) — 프로젝트는 dev 하나로 시작하고 CLI 는 쓰지 않습니다. 아래 §15-1·§15-2 의 "2개", "CLI" 부분은 기록입니다.**

### 15-0. 실제로 한 것 (1-B)

| 항목 | 결과 |
|---|---|
| 프로젝트 | `clever-green-dev` (ref `ofstskcqwcouyltcnvpf`), 서울 `ap-northeast-2`, 무료 플랜. 기존 `fish-444's Project` (멈춤 상태) 는 건드리지 않음 |
| 운영 프로젝트 | 아직 없음. 실사용자를 받기 전에 같은 파일로 만듦 — 그때 dev → prod 절차 (§15-2 의 3–6) 를 처음 밟음 |
| 적용 방법 | Supabase CLI 대신 이 세션에 연결된 Supabase 도구. 파일은 `supabase\migrations\`, 파일 이름의 번호 = 프로젝트에 기록된 적용 번호 |
| 마이그레이션 | `20261204073657_core_schema.sql` (표 13개, RLS, 권한, 가입 트리거), `20261204073700_storage_photos.sql` (비공개 버킷 `photos`: 파일 하나 10 MB, JPEG·PNG·WebP, 본인 폴더만) |
| 만든 표 | `profiles`, `workbenches`, `plants`, `water_logs`, `scans`, `photos`, `leaves`, `observations`, `day_comments`, `care_logs`, `analysis_inputs`, `stock_items`, `corrections`. `posts`·`entitlements` 는 "나중" 이라 만들지 않음 |
| §3-1 과 달라진 점 | ① 자식 표는 `(부모 id, user_id)` **복합 외래 키** — 남의 온실·식물에 행을 붙이는 것을 DB 가 막음 ② `scans` 에 `photo_id` 를 두지 않고 `photos.scan_id` 만 ③ 식물·스캔을 지워도 사진 행은 남고 연결만 비움 (파일이 조용히 버려지지 않게) ④ `observations` 의 값 열 이름은 `measured` ⑤ `photos.analysis_status` (none/pending/done/failed — "분석 대기" 표시용) ⑥ `observations`·`corrections` 는 읽기·더하기만 (고치기·지우기 권한 없음) ⑦ 로그인 안 한 방문자(anon) 는 표 권한 자체가 없음 |
| **RLS 2인 시험** | `supabase\tests\rls_two_users.sql` — 시험 사용자 A·B, **23개 항목 전부 PASS**, 끝나면 전부 되돌림 (남은 사용자·행·파일 0 확인). 내용: A 가 12개 표와 자기 폴더에 쓰기 / B 는 A 의 행을 11개 표에서 0개 읽음, 고치기·지우기 0건, A 소유로 넣기·A 의 온실에 식물 넣기·A 의 식물에 물주기 넣기 거부, A 의 사진 파일 0개 보임·수정 0건 / A 는 B 폴더에 올리기 거부 / 로그인 안 하면 표 읽기 거부·파일 0개 / 식물이 있는 온실 삭제 거부 (D25) / 계정 삭제 시 A 의 행 13개 표에서 0, B 는 그대로 |
| 시험의 한계 | 1–17 과 18–23 은 두 번에 나눠 돌렸습니다 (18번을 고쳐 다시 돌림). Supabase 는 SQL 로 `storage.objects` 를 지우는 것을 누구에게나 막으므로 **파일 삭제 권한은 SQL 로 시험하지 못했습니다** — 1-C 에서 진짜 로그인 사용자로 Storage API 를 통해 확인. 시험 사용자는 DB 에 직접 만든 것이고 카카오 로그인을 거친 사용자가 아닙니다 |
| 보안 점검 (Supabase advisor) | 지적 0건 |
| 화면 쪽 값 | `web\.env.local` 에 프로젝트 주소와 publishable 키 (공개 가능한 값, git 제외) |

### 15-1. 프로젝트

| | 개발 (dev) | 운영 (prod) |
|---|---|---|
| 쓰는 곳 | 노트북 화면, Vercel 미리보기, 폰 시험, 모든 테스트 | 실사용자 (Phase 5 부터) |
| 리전 | 서울 `ap-northeast-2` — 목록에 있음. **만든 뒤에는 바꿀 수 없음** [S16] | 같음 |
| 데이터 | 시험 사용자·시험 사진. 언제든 비워도 됨 | 빈 상태로 시작 (D41) |

- **무료 플랜의 활성 프로젝트 한도 2개를 전부 씁니다** [S9]. 다른 Supabase 프로젝트를 무료로 더 만들 수 없습니다.
- 무료 프로젝트는 **1주일 활동이 없으면 멈춥니다** [S9]. 운영 프로젝트는 Phase 5 전까지 쓰는 사람이 없으므로 그냥 두면 계속 멈춥니다. 대응: 단계가 끝날 때마다 마이그레이션을 운영에도 적용 (어차피 해야 하는 일) + 멈춰 있으면 대시보드에서 다시 켬. 오래 멈춘 프로젝트가 어떻게 되는지는 확인하지 못했습니다 (**확인 필요** — 대시보드 안내를 봐 주세요).
- 실사용자를 받기 전에 운영 쪽만 Pro 로 (백업, 멈춤 없음) — §9-2.

### 15-2. 스키마·RLS 가 dev → prod 로 가는 길

| 단계 | 하는 일 | 근거 |
|---|---|---|
| 1 | 변경은 **항상 SQL 파일** `supabase\migrations\<시각>_<이름>.sql` 로. 표·RLS 정책·`storage.objects` 정책·DB 함수 (§16 의 `move_leaf` 등) 모두. 원격 DB 를 대시보드에서 직접 고치지 않음 — 적용 기록과 어긋남 | [S19] |
| 2 | dev 에 연결 (`supabase link --project-ref <dev>`) → 적용 (`supabase db push`) | [S18][S19] |
| 3 | dev 에서 확인: RLS 2인 시험, 화면 동작 | §7-5 |
| 4 | 커밋 (GitHub) | — |
| 5 | prod 에 연결 → 적용 목록 비교 (`supabase migration list`) → 같은 파일을 적용. 적용 전 미리 보기 옵션이 있는 것으로 보이나 문서 원문으로는 확인 못 함 (**확인 필요**, 1-B) | [S18] |
| 6 | prod 확인: 표·정책 목록이 dev 와 같은지, 적용 기록 표 `supabase_migrations.schema_migrations` | [S19] |

- 도구: Supabase CLI 를 **프로젝트 안의 개발용 패키지로** (`npx supabase …`, Node.js 20 이상) [S17]. 전역 설치 없음. 로컬 DB (Docker) 는 쓰지 않고 dev 프로젝트가 그 역할을 합니다. 문서의 배포 예시는 연결과 적용 두 명령만 쓰지만 [S18] "Docker 없이 된다" 는 문장은 없어, 1-B 첫 실행에서 확인하고 Docker 를 요구하면 멈추고 보고합니다. (CLI 없이 SQL 편집기에 붙여 넣는 길도 있으나 적용 기록이 남지 않아 dev·prod 가 어긋나기 쉽습니다.)
- **prod 에 적용하는 것은 매번 소유자 승인 뒤.** 되돌리기는 "되돌리는 새 마이그레이션" 으로.
- **마이그레이션에 실리지 않는 것 — 프로젝트마다 손으로 (체크리스트 문서를 1-B 에서 만듦):** 카카오 로그인 켜기와 키·시크릿, "Allow users without an email" (D43), Site URL·Redirect URLs (dev: `http://localhost:3000/**` + Vercel 미리보기 / prod: 운영 주소만) [S3], API 키 만들기, Storage 버킷 만들기 (버킷은 스키마가 아니라 행 [S18] — SQL 로 넣을지 설정으로 할지 1-B 에서 정함).

### 15-3. 어떤 키가 어디로

| 키 | dev | prod | 절대 두지 않는 곳 |
|---|---|---|---|
| Supabase 주소 + **publishable 키** (`sb_publishable_…`, 공개 가능 [S20]) | `web\.env.local`, Vercel 의 Preview 환경 | Vercel 의 Production 환경 | — |
| Supabase **secret 키** (`sb_secret_…`; 브라우저에서 쓰면 401 [S20]) | Vercel Preview 의 서버 환경 변수 (탈퇴 처리). 노트북 시험은 터미널 환경 변수 | Vercel Production 의 서버 환경 변수 | 브라우저, 저장소, `.env.local`, 노트북의 FastAPI |
| 옛 `anon`·`service_role` 키 | 쓰지 않음 — 2027년 초 폐지 예정 [S20] | 같음 | — |
| 카카오 REST API 키 + 클라이언트 시크릿 | dev 프로젝트의 Supabase 대시보드 | prod 프로젝트의 대시보드 | 우리 코드·파일 어디에도 |
| 카카오 **서비스 앱 어드민 키** (연결 끊기, §4-7) | Vercel Preview 서버 환경 변수 | Vercel Production 서버 환경 변수 | 브라우저, 저장소, 노트북 파일 |
| DB 비밀번호 | CLI 가 물을 때만 입력. 소유자의 비밀번호 관리 도구에 | 같음 | 파일, 채팅 |
| 분석 서버 (FastAPI) 가 받는 값 | Supabase 주소 (공개 키 목록을 받는 곳), 허용 출처 — 비밀 아님, 환경 변수 | 같음 (CPU 서버) | — |
| Roboflow 키 | 터미널 환경 변수 (지금과 같음) | 서버 환경 변수 | 파일 |

카카오 앱을 dev·prod 로 나눌지는 N3 (§11-0).

---

## 16. 옛 화면에만 있던 기능 5개 (D47)

모두 새 화면으로 옮깁니다. 공통 원칙은 §7-2 와 같습니다: 분석 서버의 새 주소 (`/v1`) 는 **상태를 갖지 않고**, 필요한 것 (온실의 화분 자리·보정·잎 수정 기억·식물 위치) 을 **입력으로 받아** 결과만 돌려주며, 저장은 화면이 Supabase 에 합니다. 기존 `/api/*` 는 그대로 둡니다.

| 순서 | 기능 | 옛 주소 (`APP\main.py`) | 새로 필요한 서버 주소 | 저장 | 이 자리에 둔 이유 |
|---|---|---|---|---|---|
| **8** | **화분 자리 지정** — 선반 사진에서 화분 가운데를 찍음 | `GET·POST·DELETE /api/pots` (`:1753–1810`), `GET /api/slots` (`:1745`) | `POST /v1/pots/resolve` — 찍은 점 (사진 픽셀 + 네 모서리, 또는 비율 좌표) + 온실 크기 → `[{i,u,v,slot}]`. 원근 변환 (`homography`, `apply_h`)·가까운 자리 찾기 (`_nearest_slot`) 를 그대로 부름. `GET /v1/slots` (자리 목록) | `workbenches.pots` (화면 → Supabase) | 스캔 (순서 6) 이 "같은 자리 = 같은 식물" 로 잇는 데 씀. 스캔 주소의 입력 칸 (`pots`) 은 순서 6 에서 미리 만들어 두고, 채우는 화면이 여기 |
| **8** | **선반 모서리 보정** — 네 모서리를 찍어 cm 로 | `GET·POST·DELETE /api/calibration` (`:2585–2632`) | `POST /v1/calibration/check` — 네 점 (비율) → 쓸 수 있는지 (일직선·겹침 거부) | `workbenches.calib` | 화분 자리와 같은 "사진 위에 점 찍기" 화면이라 함께. 없으면 스캔은 지금처럼 "사진 폭 = 선반 폭" 어림 |
| **9** | **여러 장 + 원근 보정** (화분 기준 스캔 포함) | `POST /api/scan-multi` (`:2151`) — 사진별 모서리 + 구역, 또는 사진별 화분 기준점 4개 이상 | `POST /v1/scan-multi` — 사진 경로들 + 기준점 + 온실의 `pots`·`calib`·`leaf_fixes`·기존 식물 → **찾은 식물·잎만** 돌려줌 (등록 안 함) | 확인 화면 뒤 `scans`, `plants`, `leaves` (식물장 스캔 2–4단계를 같이 씀) | 화분 기준점 방식은 순서 8 의 화분 자리가 있어야 함. 식물장 스캔의 확인 흐름을 재사용 |
| **10** | **잎 옮기기** — 두 화분 사이에 걸친 잎을 다른 식물로 | `GET /api/leaves` (`:3058`), `PATCH /api/leaves/{id}` (`:3099`), `DELETE /api/leaves/fixes` (`:3134`), `GET /api/plants/{pid}/leaves` (`:2673`) | **분석 서버 주소 없음.** DB 함수 하나 `move_leaf(leaf_id, 대상 식물)`: 잎의 소속, 두 식물의 잎 수 (단계별), 수정 기억 (좌표 반경 안의 옛 기억 교체) 을 한 번에. 스캔 주소들은 `leaf_fixes` 를 입력으로 받아 다음 스캔에도 적용 | `leaves`, `plants`, `workbenches.leaf_fixes` | 스캔이 잎을 저장한 뒤에야 옮길 잎이 있음. 끌어 놓기 대신 "잎 누름 → 식물 고름" (모바일, §6-2). 잎 수 옮기는 규칙 (`_shift_leaf_count`) 은 SQL 로 옮기고 파이썬 결과와 비교 시험 (D49 와 같은 방식, `test_leaves.py`·`test_leafid.py` 사례) |
| **11** | **조명 배치 · 최적화** | `GET·POST /api/environment` (`:2952–2990`), `GET /api/placement` (`:2992`), `GET /api/placement/heatmap` (`:3000`), `POST /api/placement/optimize` (`:3007`), `POST /api/placement/apply` (`:3017`) | `POST /v1/placement/score`, `/v1/placement/heatmap`, `/v1/placement/optimize` — 입력: 식물 자리·크기, 조명, 온실 크기. `APP\placement.py` 의 `score_layout`·`heatmap`·`optimize` 가 이미 인자를 받는 함수라 감싸기만. 조명 값 정리 (개수·범위) 는 `/v1/environment/normalize` | 조명: `workbenches.env`. 옮기기 적용: DB 함수 `apply_moves` (고리 모양 이동 A→B→C→A 를 한 번에, 적용하면 잎 수정 기억 비움 — 옛 동작 그대로) | 빛 지도를 3D 바닥에 깔고 옮기기 제안을 3D 에서 보여 주므로 **3D (순서 7) 뒤.** 서버는 제안만 하고 화분은 사람이 옮긴 뒤 "적용" (옛 규칙 그대로) |

- **(2026-12-04 고침, D62) 순서 8 의 "화분 자리 지정" 화면은 만들어졌습니다** — 식물장 스캔의 수정 시트·확인 시트에 있는 "칸 바꾸기" (온실의 줄 × 칸 격자, 차 있는 칸은 서로 교환; `web/components/scan/parts.tsx` 의 `PlaceGrid`). 사진 위에 화분 가운데를 찍는 옛 방식이 아니라 칸을 고르는 방식이고, 지금은 가짜 데이터에만 저장합니다. 남은 것: `workbenches.pots` 저장과 `/v1/pots/resolve` 연결, 그리고 N1 (옛 50칸 A1–E10 과 줄-칸의 관계). **"선반 모서리 보정" 은 아직 만들지 않았습니다** (따로 단계).
- **화면 설계가 먼저입니다.** 다섯 기능은 시안에 화면이 없습니다. 순서 8 전에 `20_ui_spec.md` 에 절을 더하고 시안을 만드는 단계를 하나 둡니다 (온실 상세의 "스캔 기록" 탭과 3D 탭 안에 넣는 것을 기본으로 제안).
- **미리 해 둘 것 (순서 6):** `/v1/scan` 의 입력에 `pots`, `calib`, `leaf_fixes`, 기존 식물 자리를 처음부터 넣습니다. 그래야 순서 8–10 에서 주소 모양을 다시 바꾸지 않습니다.
- **고정된 선반 크기 문제 (N1):** 옛 코드는 60 × 40 cm·50칸·조명 3개가 상수입니다. 이 답에 따라 위 주소들의 입력이 달라집니다.
- 옛 화면의 "자리 밖 식물 자동 삭제" (N5) 도 화면 설계 때 정합니다.
- 테스트: 옛 주소와 새 주소에 같은 입력을 넣어 **같은 값**이 나오는지 (§7-5). 관련 기존 테스트 `test_pots.py`, `test_calib.py`, `test_perspective.py`, `test_placement.py`, `test_leaves.py`, `test_move.py` 는 그대로 돌립니다.

---

## 17. 1-A 를 시작하려면 (소유자 준비)

| # | 준비 | 왜 |
|---|---|---|
| 1 | **"go"** | — |
| 2 | **Node.js 설치 승인** (LTS, 20.9 이상 [N1]) — 이 PC 에 없습니다 | Next.js, Supabase CLI |
| 3 | **npm 패키지 설치 승인**: Next.js 뼈대 (TypeScript, Tailwind, shadcn/ui 포함) | 1-A 의 본체. 목록은 설치 전에 보여 드림 |
| 4 | **`C:\homefarm_data\clever_green_dev\` 만들기, `homefarm.D\` 에 정션·`.gitignore`·git 저장소 만들기 승인** | §14 |
| 5 | **T1 때 OneDrive 웹 화면을 한 번 봐 주기** (또는 제가 브라우저로 확인하는 것 허락) | 정션이 올라갔는지는 웹에서만 확실히 보임 |
| 6 | **GitHub**: 계정 + 빈 비공개 저장소 (README 없이). 이 PC 에서 `git push` 가 되도록 로그인 (첫 push 때 뜨는 창에서) | 백업 (D45). 올릴 범위는 N6 |
| 7 | **Supabase**: 계정 + 프로젝트 2개 (dev·prod, 서울). DB 비밀번호는 비밀번호 관리 도구에 | 1-A 에는 주소와 publishable 키만 필요, 본격 사용은 1-B |
| 8 | 작업 중 `homefarm.D\` 를 다른 창·기기에서 고치지 않기 | 충돌 사본 |
| 9 | (1-A 에는 필요 없음, 미리 가능) Kakao Developers 앱 "CLEVER-GREEN" — 1-C. Vercel — 1-C 의 폰 확인 | — |

1-A 에 꼭 필요한 답은 **N6** (저장소에 올릴 범위) 하나입니다. N1·N5 는 Phase 3, N2 는 1-C 전, N3 는 1-C 전, N4 는 배포 전, Q7 은 순서 12 전 (탈퇴를 만드는 1-C 전에 정하면 더 좋음) 까지 정하면 됩니다.
