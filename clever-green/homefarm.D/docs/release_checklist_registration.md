# 출시 체크리스트 — 등록 릴리스 (registration) — 2026-12-10

한 줄 = 한 일. 담당: **소유자** (계정·결제·버튼) / **Claude** (파일·확인). 상태: ☐ 안 함 · ◐ 준비됨(파일·절차만) · ☑ 끝.
분석 서버 배포는 프롬프트 8, 나머지 절차는 각 문서에 있습니다.

## 계정·인프라

| # | 항목 | 담당 | 상태 | 문서 / 메모 |
|---|---|---|---|---|
| 1 | GCP 프로젝트 만들기 + 결제 계정 연결 | 소유자 | ☐ | 프롬프트 8, `docs/60_scan_server_deploy.md` |
| 2 | GCP **예산 알림** (월 한도 금액 + 50·90·100% 메일) | 소유자 | ☐ | Billing → Budgets & alerts. 금액: [소유자 입력] |
| 3 | 분석 서버 Cloud Run 배포, `CG_ALLOWED_ORIGINS` = 운영 웹 주소 | 소유자 + Claude | ☐ | 프롬프트 8 |
| 4 | 운영 Supabase `clever-green-prod` (서울) 만들기 + 플랜 결정 (Pro 권장) | 소유자 | ◐ | `supabase/PROD_SETUP.md` 0–1 |
| 5 | 마이그레이션 10개 `db push` | 소유자 (Claude 확인) | ◐ | PROD_SETUP 2–3 |
| 6 | 운영에서 RLS·move_plants·shelf 시험 (48·10·18 PASS) | 소유자 실행, Claude 판정 | ◐ | PROD_SETUP 4 |
| 7 | 스키마 지문 비교 (save_shelf_state 주석 차이 1줄만) | Claude | ◐ | PROD_SETUP 5 |
| 8 | Auth: Email 끔, Custom Provider `kakao`, Site URL, Redirect URL | 소유자 | ◐ | PROD_SETUP 7 |
| 9 | 백업 상태 확인 | 소유자 | ◐ | PROD_SETUP 8 |
| 10 | Vercel 프로젝트 (Root `clever-green/homefarm.D/web`, 서울 함수) | 소유자 | ◐ | `web/DEPLOY.md` |
| 11 | 카카오: 운영 Redirect URI, 사이트 도메인, 동의항목 닉네임만 | 소유자 | ◐ | `docs/kakao_prod_checklist.md` |

## 환경 변수 (이름만 — 값은 각 화면에서)

| # | 항목 | 담당 | 상태 | 메모 |
|---|---|---|---|---|
| 12 | Vercel Production: `NEXT_PUBLIC_RELEASE=registration`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` (운영), `NEXT_PUBLIC_ANALYSIS_URL` (Cloud Run) | 소유자 | ☐ | DEPLOY.md 표 |
| 13 | Vercel Production 비밀: `SUPABASE_SECRET_KEY`, `KAKAO_ADMIN_KEY` (Sensitive) | 소유자 | ☐ | 없으면 탈퇴 불가 |
| 14 | `DEMO_OPEN_FIXTURE_ROUTES` 가 Production 에 **없음** | 소유자 | ☐ | 있으면 빌드가 멈춤 (가드 있음) |
| 15 | Vercel Preview 는 dev Supabase 값 | 소유자 | ☐ | 실사용자 DB 에 미리보기가 쓰지 않게 |

## 법·안내 페이지

| # | 항목 | 담당 | 상태 | 메모 |
|---|---|---|---|---|
| 16 | `/privacy`, `/terms`, `/data` 초안 검토, `[소유자 입력: …]` 채우기 | 소유자 | ◐ | 운영자 이름, 연락처, 보호책임자, 시행일, Cloud Run 지역, 만 14세 미만, 국외 이전 고지 |
| 17 | 법률 검토 (권장) | 소유자 | ☐ | 처리위탁·국외 이전 문구 |
| 18 | 검토 끝나면 "초안" 띠 지우기 | Claude | ☐ | `web/components/legal-page.tsx` |

## 운영에서 확인 (시험 계정)

| # | 항목 | 담당 | 상태 | 메모 |
|---|---|---|---|---|
| 19 | 두 번째 카카오 계정으로 로그인 → 동의 화면에 닉네임만 | 소유자 | ☐ | kakao_prod_checklist "두 번째 카카오 계정" |
| 20 | 사진 시험: 장소 만들기 → 스캔 사진 → 식물 등록 → 3D 표시 | 소유자 | ☐ | 휴대폰에서 |
| 21 | **탈퇴가 운영에서 동작**: 행 0, Storage `photos/<id>/` 0, 카카오 연결 끊김 | 소유자 실행, Claude 확인 | ☐ | `docs/delete_account_scope.md` (dev 에서는 키가 없어 실제 실행 못 함) |
| 22 | 기록·분석 탭이 안 보이고 URL 로도 안 열림 | Claude | ☐ | D110 |

## 되돌리기

| # | 항목 | 담당 | 상태 | 방법 |
|---|---|---|---|---|
| 23 | 분석 서버 | 소유자 | ☐ | Cloud Run → Revisions → 이전 리비전에 트래픽 100% |
| 24 | 웹 | 소유자 | ☐ | Vercel → Deployments → 이전 배포 → Promote to Production |
| 25 | DB | Claude 제안, 소유자 승인 | ☐ | 마이그레이션은 지우지 않고 **되돌리는 새 마이그레이션**. 열·표를 지우는 파괴적 마이그레이션은 출시 첫 주에 하지 않음 |

## 문제가 생기면

| # | 항목 | 담당 | 상태 | 메모 |
|---|---|---|---|---|
| 26 | 연락 받을 곳 정하기 (사용자 → 운영자) | 소유자 | ☐ | [소유자 입력: 이메일/연락처] — `/data`·`/privacy` 에 같은 값 |
| 27 | 오류 때 순서: 웹 되돌리기 → 원인 로그 → Claude 에 로그 붙여 주기 | 소유자 | ☐ | 키·토큰이 로그에 보이면 가리고 붙이기 |

## 첫 주 지켜보기

| # | 항목 | 담당 | 상태 | 어디서 |
|---|---|---|---|---|
| 28 | 분석 서버 오류·지연 (5xx, 응답 시간, 인스턴스 수, 비용) | 소유자 매일 1번 | ☐ | Cloud Run → Metrics / Logs, Billing |
| 29 | Supabase 오류 (Auth 실패, API 4xx/5xx, Storage 용량) | 소유자 매일 1번 | ☐ | Supabase → Logs, Reports |
| 30 | 웹 오류 (함수 오류, 실패한 배포) | 소유자 | ☐ | Vercel → Logs |
| 31 | 오류율 기준: [소유자 입력, 예: 요청의 5% 넘게 실패하면 되돌리기] | 소유자 | ☐ | 처음엔 사용자가 적어 숫자보다 건별로 봄 |
| 32 | Supabase advisor (보안·성능) 경고 0 | Claude | ☐ | 운영 만든 날 + 1주 뒤 |
