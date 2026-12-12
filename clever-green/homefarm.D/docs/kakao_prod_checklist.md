# 카카오 로그인 — 운영 체크리스트 — 2026-12-10

소유자님이 Kakao Developers 와 운영 Supabase 에서 할 일입니다. 키 값은 이 문서·저장소·채팅에 적지 않습니다.
배경: 카카오 로그인은 Supabase 기본 Kakao 제공자가 아니라 **Custom Provider (OIDC) `custom:kakao`** 입니다 (D54). 이메일 없이 닉네임만 (D43).

## 앱이 지금 요청하는 것 (코드 기준)

| 범위 (scope) | 무엇 | 어디에 쓰나 |
|---|---|---|
| `openid` | 카카오 회원번호 (`sub`) | Supabase 로그인 연결 (`auth.identities`). 탈퇴할 때 카카오 연결 끊기에 씀 (`web/lib/account/admin-deps.ts`) |
| `profile_nickname` | 닉네임 | 첫 로그인 때 `profiles.nickname` 에 한 번 복사 (`handle_new_user` 트리거). 화면 인사말 등 |

**이것 말고는 켜지 않습니다**: 이메일, 프로필 사진, 전화번호, 성별, 연령대, 생일, 카카오톡 채널 등. 범위는 코드가 아니라 Supabase 의 Custom Provider 설정 (`openid profile_nickname`) 에서 정해집니다 — 두 곳 (카카오 동의항목, Supabase scopes) 이 같아야 `KOE205` 가 나지 않습니다.

## dev 와 같은 카카오 앱을 쓸지 (N3)

- **추천: 같은 앱 "CLEVER-GREEN" (ID 1679329) 에 운영 주소를 더함.** 동의 화면·앱 이름이 하나로 유지되고 설정할 곳이 적습니다. 대신 dev 시험 사용자와 운영 사용자가 같은 카카오 앱에 연결됩니다 (회원번호는 앱마다 다르므로, 앱을 나중에 나누면 기존 사용자의 회원번호가 바뀝니다 — 나누려면 실사용자 전에).
- 다른 방법: 운영용 앱을 새로 만듦 — 완전히 분리되지만 아래 1–6 을 처음부터 한 번 더.

## Kakao Developers 에서 (앱 → 메뉴 이름은 콘솔 개편으로 다를 수 있음)

- [ ] 1. **앱 기본 정보**: 앱 이름·아이콘 (사용자 동의 화면에 보임). 개인정보 처리방침 주소 칸이 있으면 `<운영 웹 주소>/privacy`.
- [ ] 2. **플랫폼 → Web → 사이트 도메인**: 운영 웹 주소 (`https://<프로젝트>.vercel.app` 또는 자기 도메인). dev 의 `http://localhost:3000` 은 그대로 둬도 됨.
- [ ] 3. **카카오 로그인 → 활성화 ON**.
- [ ] 4. **카카오 로그인 → OpenID Connect ON** (dev 에서 이미 켬, D54 — 같은 앱이면 확인만).
- [ ] 5. **Redirect URI 추가**: `https://<운영 ref>.supabase.co/auth/v1/callback` — 카카오는 우리 웹이 아니라 **Supabase** 로 돌려보냅니다. 글자 하나까지 같아야 함. dev 의 `https://ofstskcqwcouyltcnvpf.supabase.co/auth/v1/callback` 은 그대로.
- [ ] 6. **동의항목**: 닉네임 (`profile_nickname`) 만 — "필수 동의" 권장 (없으면 이름 없는 사용자가 생김). 동의 목적 문구 예: "서비스 안에서 이름 대신 보여 드리기 위해". 다른 항목은 꺼 둔 상태 그대로.
- [ ] 7. **보안 → Client Secret**: 사용함. 값은 운영 Supabase 의 Custom Provider 에만 넣음 (같은 앱이면 dev 와 같은 값).
- [ ] 8. **앱 키 → 어드민 키**: 운영 Vercel 의 `KAKAO_ADMIN_KEY` (Production, Sensitive) 에만. 탈퇴 때 연결 끊기 (`POST /v1/user/unlink`) 에 씀. 브라우저·저장소·노트북 파일 금지.
- [ ] 9. 비즈 앱 전환: **필요 없음** (닉네임은 검수 없는 기본 항목, D43). 결제를 붙일 때 다시 봄.

## 운영 Supabase 에서 (`supabase/PROD_SETUP.md` 7단계와 같음)

- [ ] Custom Provider (OIDC) 추가: 식별자 `kakao` → 코드에서 `custom:kakao`. Issuer `https://kauth.kakao.com`. Client ID = **REST API 키**. Client Secret = 7번 값. Scopes `openid profile_nickname`. 이메일 없는 사용자 허용 켬.
- [ ] Email 로그인 끔 (D55).
- [ ] Site URL = 운영 웹 주소, Redirect URLs = `<운영 웹 주소>/auth/callback`.

## 두 번째 카카오 계정으로 시험

1. 소유자님 계정이 아닌 다른 카카오 계정 (가족 계정 등) 을 준비. 앱이 "개발 중" 상태라 팀원만 로그인되면 Kakao Developers → 팀 관리에서 그 계정을 팀원으로 추가 (**확인 필요** — 콘솔에서 앱 상태를 봐 주세요).
2. 시크릿 창에서 `<운영 웹 주소>/login` → 카카오 로그인 → 동의 화면에 **닉네임만** 보이는지 확인 (다른 항목이 보이면 멈춤).
3. 첫 화면이 열리고 장소 목록이 비어 있으면 성공. 운영 Supabase → Authentication → Users 에 사용자 1명, Table Editor → `profiles` 에 닉네임.
4. 장소 하나 + 스캔 사진 1장 → `/account` 에서 "탈퇴" 입력 → 탈퇴. Users·`profiles`·Storage `photos/<user_id>/` 가 비었는지, 카카오 계정 → 연결된 서비스에서 앱이 사라졌는지 확인.
5. 같은 계정으로 다시 로그인하면 동의 화면이 다시 나와야 정상 (연결이 끊겼으므로).

자주 나는 오류: `KOE205` 동의항목과 scopes 가 다름 / `KOE006` Redirect URI 불일치 / `KOE101` Client ID 잘못 / 로그인 후 `/login?msg=failed` 는 Supabase Redirect URLs 에 `/auth/callback` 이 없을 때.
