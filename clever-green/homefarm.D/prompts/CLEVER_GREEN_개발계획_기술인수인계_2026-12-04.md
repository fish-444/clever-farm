# CLEVER-GREEN 개발 계획 및 기술 인수인계

## 1. 프로젝트 개요

CLEVER-GREEN은 CLEVER-FARM 프로젝트의 소프트웨어 서비스에 해당한다. 별도의 전용 재배 디바이스 없이 사용자가 촬영한 식물 이미지와 관리 기록을 기반으로 식물의 상태를 분석하고 관리 솔루션을 제공하는 서비스이다.

핵심 서비스 구조:

**Image + Log → Agent → Solution**

주요 기능:
- 이미지 기반 반자동 식물 개체 등록 워크벤치
- 식물 개체 및 재배 환경 관리
- 자재 및 재배 기록 캘린더
- 다시점 이미지 기반 식물 상태 분석
- 생육 데이터 및 시계열 분석
- 식물 개체별 AI 관리 Agent
- 추후 외부 AI와 연동하기 위한 MCP 지원

## 2. 개발 방향

PC 웹사이트와 모바일 앱을 별도로 개발하지 않고, 하나의 웹 애플리케이션을 기반으로 서비스를 구축한다.

핵심 기능을 우선 완성한 후 PWA(Progressive Web App)를 적용하여 PC, Android, iOS에서 설치 가능한 서비스로 확장한다.

단, PWA 전환에 따른 재개발을 최소화하기 위해 모바일 대응과 기기별 호환성은 초기 개발 단계부터 고려한다.

기존에 구현된 기능과 기술 스택은 최대한 유지하며, 불필요한 프레임워크 변경이나 전체 코드 재작성은 지양한다.

## 3. 권장 기술 스택

| 구분 | 기술 |
|---|---|
| Frontend | Next.js, TypeScript |
| UI/UX | Tailwind CSS, shadcn/ui |
| Backend | FastAPI |
| Database | Supabase PostgreSQL |
| Authentication | Kakao Developers + Supabase Auth |
| Image Storage | Supabase Storage |
| Plant Analysis | 기존 Python 기반 분석 모델 |
| AI Agent | LLM, Tool Calling, MCP |
| Frontend Deployment | Vercel |
| Backend Deployment | 별도 CPU/GPU 서버 |
| Mobile Application | PWA |
| Version Control | GitHub |

위 기술 스택은 권장 구성이다. 기존 프로젝트의 기술 스택과 충돌할 경우 현재 구조를 우선 분석하고 변경 필요성을 판단한다.

## 4. PWA 적용 계획

### 4.1 초기 개발 단계

다음 사항은 웹사이트 개발 단계부터 고려한다.

- PC, 태블릿, 모바일 반응형 UI
- 화면 크기에 따른 레이아웃 변경
- 터치 인터페이스 지원
- 마우스 Hover에 의존하지 않는 기능 구현
- 모바일 카메라 및 이미지 업로드 지원
- 이미지 압축 및 전송 최적화
- 프론트엔드와 백엔드의 분리
- HTTPS 환경 지원
- 기기별 브라우저 호환성
- 인증 세션 유지
- 네트워크 연결 실패 및 복구 처리
- 모바일 Safe Area 대응

### 4.2 핵심 기능 완성 후 적용

- Web App Manifest
- PWA 앱 이름 및 아이콘
- Standalone Display Mode
- Service Worker
- 정적 리소스 캐싱
- 오프라인 데이터 조회
- IndexedDB 기반 임시 기록 저장 및 동기화
- Web Push Notification
- PWA 설치 안내
- 업데이트 및 캐시 버전 관리

오프라인 상태에서는 가능한 범위에서 기록 작성 및 조회 기능을 지원하고, 서버 연산이 필요한 AI 분석 기능은 네트워크 연결 후 수행하도록 설계한다.

개인정보와 사용자별 민감한 데이터는 무분별하게 캐싱하지 않는다.

### 4.3 지원 환경

- Windows: Chrome, Edge
- Android: Chrome 기반 PWA
- iOS: Safari 기반 홈 화면 설치
- macOS: 지원 브라우저 기반 PWA

OS 및 브라우저에 따른 카메라, 푸시 알림, 백그라운드 실행, 블루투스 접근 제한을 사전에 검토한다.

지속적인 센서 수집과 AI 모델 실행은 PWA의 백그라운드 동작에 의존하지 않고 별도 서버에서 처리한다.

## 5. 카카오 로그인 연동

CLEVER-GREEN의 로그인은 Kakao Developers의 카카오 로그인을 이용한다.

권장 인증 구조:

```text
CLEVER-GREEN Frontend
        ↕
Supabase Auth
        ↕
Kakao OAuth 2.0
```

카카오에서는 사용자 인증을 담당하며, Supabase Auth에서는 서비스 내부 사용자 식별 및 세션 관리를 담당한다.

### 5.1 Kakao Developers 설정

- CLEVER-GREEN 애플리케이션 등록
- 카카오 로그인 활성화
- REST API Key 설정
- Client Secret 설정
- Redirect URI 등록
- 서비스 도메인 등록
- 필요한 사용자 정보 동의 항목 설정
- 서비스 이용약관 및 개인정보처리방침 준비

개인정보는 서비스 운영에 필요한 최소한의 항목만 요청한다.

### 5.2 Supabase Auth 설정

- Kakao OAuth Provider 활성화
- REST API Key 및 Client Secret 연결
- OAuth Callback URL 설정
- 개발 및 운영 환경 Redirect URL 분리
- 로그인 세션 및 토큰 관리
- 신규 사용자 자동 등록
- 로그아웃 및 회원 탈퇴 처리

Supabase를 사용할 경우 Kakao Developers의 Redirect URI는 Supabase에서 제공하는 인증 Callback URL을 사용한다.

### 5.3 사용자 데이터 관리

카카오 계정의 이메일을 기본 식별자로 사용하지 않고, Supabase Auth에서 발급한 고유 사용자 ID(UUID)를 기준으로 데이터를 연결한다.

```text
User
 ├─ Profile
 ├─ Workbench
 │   └─ Plant
 │       ├─ Images
 │       ├─ Management Logs
 │       └─ Analysis Results
 ├─ Calendar
 ├─ Inventory
 └─ Subscription
```

위 구조는 워크벤치가 여러 식물 개체를 관리한다는 가정에 따른 초안이다.

PostgreSQL의 Row Level Security(RLS)를 적용하여 사용자가 본인 소유의 데이터에만 접근할 수 있도록 한다.

### 5.4 보안 요구사항

- Client Secret 및 서버 전용 API Key 노출 금지
- 환경변수를 이용한 인증 정보 관리
- 백엔드에서 사용자 인증 토큰 검증
- 사용자별 DB 및 Storage 접근 권한 검증
- 로그인 세션 만료 및 갱신 처리
- 계정 삭제 시 관련 데이터 처리 정책 수립
- PWA 설치 상태에서 OAuth 로그인 및 리다이렉트 검증

## 6. 수익화 연동 계획

- 기본 캘린더 무료
- 기본 워크벤치 3개 무료
- 추가 워크벤치 1개당 1,000원 구매
- 식물 분석 기능 월 3,900원 구독

구매 및 구독 상태는 사용자 계정과 연결한다.

유료 기능에 대한 접근 권한은 프론트엔드에서만 제한하지 않고 백엔드에서도 검증한다.

결제 시스템 자체는 핵심 기능 구현 후 연결하되, 사용자별 기능 접근 권한과 구매·구독 정보의 데이터 구조는 초기부터 고려한다.

## 7. 개발 우선순위

### Phase 1. Infrastructure
- 기존 프로젝트 구조 분석
- 데이터베이스 스키마 설계
- 카카오 로그인 연동
- 사용자 인증 및 권한 관리
- 공통 UI 및 반응형 레이아웃

### Phase 2. Core Features
- 워크벤치
- 식물 개체 등록
- 이미지 관리
- 캘린더
- 재배 기록
- 자재 관리

### Phase 3. Intelligence
- 기존 식물 분석 모델 연동
- 다시점 이미지 분석
- 시계열 생육 데이터 관리
- AI Agent
- MCP 연동

### Phase 4. Monetization
- 워크벤치 추가 구매
- 분석 모델 구독
- 사용자별 기능 접근 권한 관리

### Phase 5. PWA
- Manifest 및 Service Worker
- 설치 기능
- 오프라인 기능
- 푸시 알림
- 모바일 환경 최적화
- 카카오 로그인 호환성 테스트
- 서비스 배포

## 8. Claude Code 작업 지침

현재 프로젝트의 코드와 디렉터리 구조를 먼저 분석하고 다음 내용을 확인할 것.

1. 현재 구현된 기능과 미구현 기능
2. 현재 프론트엔드 및 백엔드 기술 스택
3. 데이터베이스 및 사용자 인증 구조
4. 카카오 로그인 연동에 필요한 변경 사항
5. 향후 PWA 전환에 영향을 주는 구조적 문제
6. 모바일 환경에서 발생할 수 있는 호환성 문제
7. 기존 기능을 유지하면서 확장할 수 있는 방법
8. 단계별 구현 및 검증 계획

즉시 전체 코드를 수정하지 말고, 먼저 현재 구조와 목표 구조의 차이를 분석하여 개발 계획을 작성할 것.

카카오 로그인 및 PWA 관련 기술 사양은 구현 시점의 공식 문서를 기준으로 검증할 것.

### 공식 기술 문서

- https://developers.kakao.com/docs/ko/kakaologin/common
- https://supabase.com/docs/guides/auth/social-sign-in/auth-kakao
- https://nextjs.org/docs/app/guides/progressive-web-apps
- https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps
