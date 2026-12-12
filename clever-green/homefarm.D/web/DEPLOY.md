# 웹 배포 (Vercel) — 등록 릴리스 — 2026-12-10

소유자님이 계정을 만들고 버튼을 누르는 순서입니다. Claude Code 는 이 문서와 빌드 가드만 준비했고, 아무것도 배포하지 않았습니다.
키 값은 어디에도 적지 않습니다. 아래 표에는 **이름**만 있습니다.

## 왜 Vercel

- Next.js 16 을 만든 곳이라 설정 없이 빌드됩니다. `proxy.ts`(로그인 확인)·서버 경로(`/account/delete`)가 그대로 동작합니다.
- 함수 지역에 서울(`icn1`)이 있어 Supabase(서울)와 가깝습니다.
- GitHub 비공개 저장소를 연결하면 `main` 에 올릴 때마다 운영 배포, 다른 브랜치는 미리보기 배포가 됩니다. 이전 배포로 한 번에 되돌릴 수 있습니다.
- 안 쓰는 이유가 생긴다면: 무료(Hobby) 플랜은 **비상업용**입니다. 돈을 받기 시작하면 Pro 로 바꿔야 합니다(가격은 가입 화면에서 확인). 지금 등록 릴리스는 무료로 시작할 수 있는지 소유자님이 약관을 보고 정해 주세요.

## 소유자 순서

1. vercel.com 가입 (GitHub 계정으로). 결제 정보는 Pro 를 고를 때만.
2. **Add New → Project → Import** `fish-444/clever-farm` (비공개 저장소 접근 허용은 이 저장소 하나만).
3. 프로젝트 설정
   | 항목 | 값 |
   |---|---|
   | Framework Preset | Next.js (자동) |
   | Root Directory | `clever-green/homefarm.D/web` |
   | Build Command | 기본값 (`npm run build` — `prebuild` 가 `../mockup` 에서 데모 파일을 복사하므로 Root Directory 밖 파일도 받아야 함: **"Include files outside the root directory" 켜짐** 확인) |
   | Install Command | 기본값 (`npm ci`, `package-lock.json` 사용) |
   | Node.js Version | 24.x (목록에 없으면 22.x. Next 16 은 20.9 이상) |
   | Function Region | Settings → Functions → **Seoul (icn1)** |
4. 환경 변수 입력 (아래 표). **Production** 과 **Preview** 를 따로 넣습니다. 비밀 값은 "Sensitive" 로.
5. Deploy. 첫 배포 주소(`https://<프로젝트>.vercel.app`)를 받습니다.
6. (선택) 자기 도메인 연결: Settings → Domains. 도메인을 쓰면 아래 7–8 의 주소는 그 도메인으로.
7. 운영 주소를 세 곳에 넣습니다:
   - 운영 Supabase → Authentication → URL Configuration: Site URL = 운영 주소, Redirect URLs = `<운영 주소>/auth/callback` (`supabase/PROD_SETUP.md` 6단계)
   - 분석 서버(Cloud Run) 환경 변수 `CG_ALLOWED_ORIGINS` = 운영 주소 (프롬프트 8)
   - 카카오: `docs/kakao_prod_checklist.md`
8. 운영 주소에서 확인: `/login` → 카카오 로그인 → 장소 만들기 → 스캔 사진 1장 → `/account` 탈퇴 (시험 계정으로). `docs/release_checklist_registration.md` 의 항목.

## 환경 변수

`NEXT_PUBLIC_` 로 시작하는 값은 **빌드할 때 화면 코드에 박혀 브라우저로 갑니다** — 공개해도 되는 값만 둡니다. 바꾸면 다시 배포해야 적용됩니다.

| 이름 | 공개/비밀 | dev 값 어디서 | prod 값 어디서 | Vercel 환경 |
|---|---|---|---|---|
| `NEXT_PUBLIC_RELEASE` | 공개 | `.env.local` (보통 비움 = full) | 글자 그대로 `registration` | Production. Preview 도 `registration` 권장 |
| `NEXT_PUBLIC_SUPABASE_URL` | 공개 | dev 프로젝트 Settings → API | **운영** 프로젝트 Settings → API | Production = 운영, Preview = dev |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | 공개 (`sb_publishable_…`) | dev 프로젝트 Settings → API Keys | 운영 프로젝트 Settings → API Keys | Production = 운영, Preview = dev |
| `NEXT_PUBLIC_ANALYSIS_URL` | 공개 | `http://127.0.0.1:8457` (노트북) | Cloud Run 서비스 주소 (프롬프트 8, `https://…run.app`) | Production·Preview |
| `NEXT_PUBLIC_MEASURE_URL` | 공개 | 비움 또는 노트북 주소 | **비움** — 등록 릴리스는 기록 화면을 쓰지 않음. 비우면 개체 사진은 측정 없이 저장 | 넣지 않음 |
| `SUPABASE_SECRET_KEY` | **비밀** (`sb_secret_…`) | 노트북 시험 때만 터미널 환경 변수 | 운영 프로젝트 Settings → API Keys → Secret keys | Production 만, Sensitive. 없으면 탈퇴 화면이 "처리할 수 없어요" |
| `KAKAO_ADMIN_KEY` | **비밀** | 노트북 시험 때만 터미널 | Kakao Developers → 앱 → 앱 키 → 어드민 키 | Production 만, Sensitive |
| `DEMO_OPEN_FIXTURE_ROUTES` | — | `.env.local` 에서 `1` 가능 (개발 서버 전용) | **넣지 않음.** 있으면 운영 빌드가 멈춥니다 (아래 가드) | 어디에도 넣지 않음 |

코드에는 있지만 Vercel 에 넣지 않는 것: `NODE_ENV` (Vercel 이 정함), `APP_URL`·`TEST_PASSWORD` (`scripts/` 의 시험 스크립트 전용).
분석 서버 쪽 변수(`CG_ALLOWED_ORIGINS`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` 등)는 `docs/60_scan_server_deploy.md`.

### 분석 서버 (Cloud Run, D127) 와 맞출 것

- `NEXT_PUBLIC_ANALYSIS_URL` = `<CLOUD_RUN_URL>` — 배포 전까지 자리표시. 개발은 노트북 주소 그대로.
- 서버 쪽 `CG_ALLOWED_ORIGINS` 에 **이 웹의 주소**(끝 `/` 없이)를 넣어야 브라우저가 서버를 부를 수 있음. 서버의 Supabase URL·publishable key 는 웹과 **같은 프로젝트** 값.
- 순서는 `deploy/cloudrun/README.md`. 웹 배포는 이 준비에 들어 있지 않음.

## 빌드 가드

`next.config.ts` 가 운영 빌드에서 `DEMO_OPEN_FIXTURE_ROUTES` 가 **값과 상관없이 있기만 해도** 빌드를 멈춥니다 (`lib/demo-entry.ts` 의 `prodBuildProblem`).
운영 빌드 = Vercel 의 `VERCEL_ENV=production`. 노트북에서 시험하려면 `CHECK_PROD_ENV=1` 을 붙여 빌드합니다.
이 플래그는 원래도 `next dev` 에서만 효과가 있어 운영에서는 무시되지만(D63), 잘못 넣은 것을 조용히 넘기지 않으려고 막습니다.

## 브라우저로 비밀이 가지 않는지 (2026-12-10 확인)

- 코드의 `NEXT_PUBLIC_` 이름은 위 5개뿐이고 모두 공개 값입니다.
- 가짜 비밀 값(`SUPABASE_SECRET_KEY`, `KAKAO_ADMIN_KEY` 에 표식 문자열)을 넣고 `NEXT_PUBLIC_RELEASE=registration` 으로 운영 빌드 → `.next/static`(브라우저로 가는 파일)과 `.next/server` 어디에도 표식이 없음. 비밀 키는 요청 때 서버에서만 읽습니다.
- `.next/static` 에 보이는 `sb_secret_` 글자는 supabase-js 가 키 모양을 검사하는 코드(`startsWith("sb_secret_")`)이고 값이 아닙니다.

## 되돌리기

Vercel → Deployments → 이전 배포 → **Promote to Production** (Instant Rollback). 환경 변수만 바꾼 경우에도 다시 배포해야 적용됩니다.
