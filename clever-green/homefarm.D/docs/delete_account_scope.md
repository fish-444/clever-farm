# 계정 삭제 범위 — 2026-12-10

"계정 삭제"(`/account` → `POST /account/delete`, `web/lib/account/delete-account.ts` + `admin-deps.ts`, D48/D55)가 지금 무엇을 지우는지.
순서: 읽기 → 카카오 연결 끊기 → Storage 파일 삭제 → 사용자 삭제(표의 행은 `ON DELETE CASCADE`로 같이 삭제). 앞 단계가 실패하면 사용자를 지우지 않으므로 다시 로그인해서 재시도할 수 있다.

확인 방법: 마이그레이션 파일 + dev DB 읽기 전용 조회(2026-12-10: public 표 13개, `auth.users`를 가리키는 FK 전부 cascade, 버킷 `photos` 1개) + `supabase/tests/rls_two_users.sql` 22·23번(사용자 A 삭제 → A의 행 0, B의 13개 표 행 수 그대로; dev에서 PASS, 항상 롤백).

| 무엇 | 어디 | 지워짐 | 어떻게 / 비고 |
|---|---|---|---|
| 로그인 계정 | `auth.users` | 예 | `auth.admin.deleteUser` |
| 로그인 연결·세션 | `auth.identities`, `auth.sessions` 등 | 예 | `auth.users` cascade (Supabase 내부) |
| 카카오 앱 연결 | 카카오 | 예 | 카카오 unlink API (`KAKAO_ADMIN_KEY`) |
| 프로필(닉네임) | `profiles` | 예 | cascade |
| 장소(선반·창가 등, 새 장소 열 `kind`, `photos_per_scan` 포함) | `workbenches` | 예 | cascade. 장소 열은 같은 행이라 같이 사라짐 |
| 식물(`placed_at`, 자리, 휴지통 행 포함) | `plants` | 예 | cascade. `move_plants`는 새 표를 만들지 않음 |
| 물 준 기록 | `water_logs` | 예 | cascade |
| 관리 기록 | `care_logs` | 예 | cascade |
| 날짜 메모 | `day_comments` | 예 | cascade |
| 사진 기록(행) | `photos` | 예 | cascade |
| 관찰값 | `observations` | 예 | cascade (사용자는 직접 못 지우는 append-only 표지만 계정 삭제 땐 지워짐) |
| 잎 | `leaves` | 예 | cascade |
| 스캔(결과, 항목 상태, 스냅샷) | `scans` | 예 | cascade |
| 수정 기록·스캔 행동 기록 | `corrections` | 예 | cascade (append-only, 계정 삭제 땐 지워짐) |
| 분석 입력 | `analysis_inputs` | 예 | cascade |
| 재고 | `stock_items` | 예 | cascade |
| 휴지통 | 위 표들의 `deleted_at` 행 | 예 | 별도 표 없음, 같은 행이라 같이 지워짐 |
| 사진 파일(기록 사진, 스캔 사진) | Storage `photos/<user_id>/...` | 예 | `photos` 표의 경로 + 폴더 실제 목록을 합쳐 1000개씩 삭제. 다른 사용자 폴더 경로는 걸러냄. 스캔 사진도 같은 버킷·같은 폴더 |
| 분석 서버(FastAPI) | `api/` | 저장 안 함 | 코드상 요청 사진을 메모리에서만 연다(`scan_engine.py` `io.BytesIO`). 디스크 쓰기는 개발용 `try_real_photos.py`(로컬 사진)뿐 |
| 내보내기 파일 | 사용자 기기 | 해당 없음 | 사용자가 내려받은 zip은 서버에 없음 |

## 남는 것

- 없음(사용자 소유 데이터 기준).
- 참고: Storage 객체는 `auth.users`에 FK가 없어서 사용자 삭제만으로는 지워지지 않는다. 그래서 코드가 파일을 먼저 지우고, 실패하면 사용자를 지우지 않는다(단위 테스트 "file removal fails" 확인).
- 참고: 삭제 직후 5~63초 동안 주인이 파일을 다운로드할 수 있는 Supabase 캐시 현상(2026-12-04 측정, `supabase/README.md`).

## 확인 못 한 것

- 실제 계정 삭제 전 과정(카카오 unlink + Storage API + admin deleteUser)을 dev에서 실제로 돌린 적 없음: 서버 비밀 키(`SUPABASE_SECRET_KEY`, `KAKAO_ADMIN_KEY`)가 환경에 없다. 단위 테스트(가짜 의존성 10개)와 SQL cascade 확인만 했다.
- 서버 로그(호스팅 사업자 로그)에 남는 것은 배포 전이라 해당 없음.
