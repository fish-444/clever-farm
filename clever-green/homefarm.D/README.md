# homefarm.D — 홈팜 A·C 를 위한 앱 하나, DB 하나

지금 만드는 것은 **CLEVER-GREEN** — Supabase (DB·로그인·사진) + Next.js 화면 (`web/`) + 식물장 스캔 분석 서버 (`api/`). 처음의 "노트북·SQLite 앱 하나" 계획 (D1–D10) 은 D34–D42 에서 바뀌었고, 그 기록은 `docs/decisions.md` 에 있습니다.

- 개발 DB 는 Supabase 프로젝트 `clever-green-dev` 하나뿐 (운영 프로젝트 없음, D53). 배포하지 않았습니다.
- git 은 이 PC 안에서만 (D52, GitHub 없음).

## 상태 (2026-12-06)

| 부분 | 된 것 | 확인한 것 (증거) | 알려진 한계 | 남은 일 |
|---|---|---|---|---|
| DB·권한 (Supabase) | 표 13개 + 열 추가, 행 단위 보안 (본인 줄만), 비공개 사진 버킷 (D53, D64, D66, D70) | 2인 시험 `supabase/tests/rls_two_users.sql` 41/41, `shelf_state_two_users.sql` 18/18 PASS (2026-12-06) | 무료 요금제 = 서버 백업 없음 | 운영 프로젝트 (D53), 노트북 밖 백업 (Q7) |
| 로그인·탈퇴 | 카카오 (Supabase Auth), 로그아웃, 탈퇴 `/account` (D54, D55) | 로그인·로그아웃 실제 확인, Storage 14 + 세션 9 항목 PASS, 탈퇴 단위 테스트 | 탈퇴는 실제로 돌려 보지 않음 (서버 비밀 키 필요) | 탈퇴 실제 확인, 폰 확인, 카카오 공식 버튼 |
| 식물장 스캔 화면 | 사진 → 자동 등록 → 확인 필요·수정 → 재스캔 → 되돌리기, Supabase 저장 (D56–D64) | 화면 테스트 (`npm test`), 예시 사진으로 로그인 저장 1회 | 로그인 상태로 전 과정을 걸어 보지 않음 | 로그인 걸어 보기 |
| 스캔 분석 서버 `api/` | **진짜 모델 v14 (포기·잎) 이 기본** (`api/run_server.py`, D68). 가짜 응답 `CG_SCAN_ENGINE=stub` 은 시험용 | `python -m pytest api/tests` 51 통과, 실제 사진 8장 돌려 봄 (D69) | 알로카시아만, 화분 모델 없음, 선반 끝이 비면 자리를 묻기만 함 (D69), 숫자는 제안값 | 배포 (`docs/60_scan_server_deploy.md`), 선반 보정 (D62) |
| 기록 탭 | 달력·그날 기록·추가/고치기/지우기, 물 줄 날 (잠정 프로필) (D66, D67) | 화면 테스트, 물주기 규칙 대조표 1,668 경우, 데모 걸어 보기 `web/scripts/shoot-screens.mjs … records` | 프로필은 알로카시아만 | — |
| 휴지통·내려받기·되살리기 | 지운 기록·되돌린 스캔의 식물 → 휴지통 → 복원, "내 데이터 내려받기" zip = JSON + 사진 파일, "파일에서 되살리기" (D70–D73). 휴지통은 기간 없이 (D71) | 2인 시험 34–48 (되살리기: 중복 없음, 덮어쓰지 않음, 남의 파일 거절, 남의 식물에 붙이기 거절), 화면 테스트 (zip 바이트·CRC, 되살리기 흐름), Python `zipfile` 로 zip 확인, 데모에서 지우기 → 휴지통 → 복원 | 내려받기·되살리기를 로그인 상태로 눌러 보지 않음, 사진은 전부 메모리에 모음, 데모에는 식물 휴지통 없음 | 로그인 상태로 내려받기 → 지우기 → 되살리기 한 번 걸어 보기 |

## 화면 실행 (`web/`)

Node.js 26 LTS 가 설치돼 있습니다. `web` 폴더에서:

```
npm install        (처음 한 번, 또는 package.json 이 바뀐 뒤)
npm run dev        → http://localhost:3000
npm run lint
npm run build
```

`web/.env.example` 을 `web/.env.local` 로 복사해 값을 채웁니다 (공개해도 되는 값만; 비밀 키는 파일에 쓰지 않음).

**식물장 스캔 (로그인, 실제 저장):** 분석 서버를 먼저 켭니다. `homefarm.D` 폴더에서 (PowerShell):

```
$env:CG_MODELS_DIR = "C:\homefarm_data\clever_green_models"; & "$env:USERPROFILE\.venvs\homefarm_c\Scripts\python.exe" api\run_server.py
```

127.0.0.1:8457, 진짜 모델 (포기·잎 v14, 알로카시아만, D68). 상태는 `http://127.0.0.1:8457/health`. 가중치가 없으면 시작할 때 말하고 스캔은 503 (가짜 답을 내지 않음). 로그인한 뒤 `http://localhost:3000/greenhouses` 에서 온실을 만들고 "식물장 스캔". 서버를 켜지 않으면 "분석 서버에 연결할 수 없어요 — 기록은 저장됩니다".

- 시험용 가짜 응답: 위에서 `$env:CG_SCAN_ENGINE = "stub"` 을 더하거나 `api\run_stub.py` (모델 아님).
- 사진 파일로 바로: `api\try_real_photos.py <출력 폴더> 3x5 <사진들>`.

**가짜 데이터로 보기:** 아래 개발용 입구로 로그인 없이 `http://localhost:3000/greenhouses/gh-a`.

카카오 로그인이 아직 안 될 때는 **개발용 입구**로 봅니다 (운영 빌드에서는 동작하지 않음, D63). PowerShell 에서:

```
$env:DEMO_OPEN_FIXTURE_ROUTES = "1"; npm run dev
```

- 화면에서 한 일은 이 브라우저에만 저장됩니다 (새로고침해도 남음). 처음으로 돌리려면 오른쪽 아래 "데모 초기화 (개발용)".
- 분석 서버가 꺼졌을 때 화면: `/greenhouses/gh-a/scan/new?demo=fail` (개발용).

## 문서

- `docs/00_survey.md` — A·C 조사
- `docs/10_design.md` — 설계 제안
- `docs/20_ui_spec.md` — 모바일 화면 사양 (S0–S4, 온실별 구조, 3D 보기)
- `docs/30_kakao_login.md` — 카카오 로그인 (콘솔 체크리스트, 규칙, 기록 소유 설계)
- `docs/40_clever_green_gap_plan.md` — CLEVER-GREEN: 현재 ↔ 목표 차이, 스키마·로그인·이전 순서·단계 계획
- `docs/50_shelf_scan_backend_proposal.md` — 식물장 스캔 백엔드 연결 제안
- `docs/60_scan_server_deploy.md` — 분석 서버 배포 준비
- `docs/70_recovery.md` — 지우기·되살리기·백업 점검 (휴지통, 내려받기)
- `docs/shelf_scan_contract_draft.md` — 식물장 스캔 데이터 계약 초안 (C 로 돌려보낼 것 포함)
- `docs/decisions.md` — 결정 기록 (D1–)
- `auth/` — 카카오 로그인 모듈 (FastAPI 라우터)
- `mockup/` — 클릭되는 정적 시안 (가짜 데이터)
- `prompts/` — 지시서
