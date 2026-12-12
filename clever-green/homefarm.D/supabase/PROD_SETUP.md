# 운영 Supabase 만들기 — `clever-green-prod` — 2026-12-10

소유자님이 순서대로 누르는 문서입니다. Claude Code 는 이번에 운영 프로젝트를 만들거나 아무것도 적용하지 않았습니다.
dev 의 데이터는 운영으로 옮기지 않습니다 (빈 상태로 시작, D41). 키·비밀번호는 문서·채팅·저장소에 적지 않습니다.

## 0. 프로젝트 한도 (D46 → D53)

| 지금 (2026-12-10, 조직 하나) | 상태 |
|---|---|
| `fish-444's Project` (서울) | **멈춤 (INACTIVE)** — 건드리지 않기로 함 (D53) |
| `clever-green-dev` (서울) | 활성 |

- 무료 플랜은 **활성 프로젝트 2개**까지입니다 (계획 §15-1). 멈춘 프로젝트는 활성 수에 들지 않는 것으로 알고 있으나 **확인 필요** — 새 프로젝트 버튼이 막히는지로 확인됩니다.
- 막히면 고를 것:
  - (a) 조직을 **Pro 로 올림** — 추천. 운영은 어차피 실사용자 전에 Pro 가 필요합니다 (1주일 안 쓰면 멈추지 않음, 매일 백업; 계획 §9-2). Pro 는 조직 단위이고, 프로젝트마다 컴퓨트 비용이 붙을 수 있습니다 (금액은 결제 화면에서 확인).
  - (b) 멈춘 `fish-444's Project` 를 지움 — 그 안의 데이터가 사라집니다. 소유자님만 정할 수 있습니다.
  - (c) 무료로 운영을 시작 — 1주일 활동이 없으면 멈추고 백업이 없습니다. 실사용자에게는 권하지 않습니다.

## 1. 프로젝트 만들기

- 이름 `clever-green-prod`, 지역 **Northeast Asia (Seoul) `ap-northeast-2`** (만든 뒤 못 바꿈).
- DB 비밀번호: 비밀번호 관리 도구에 저장. 다시 보여 주지 않습니다.
- 만든 뒤 프로젝트 ref (주소의 `https://<ref>.supabase.co` 부분) 를 확인합니다. ref 는 비밀이 아닙니다.

## 2. CLI 연결

dev 는 CLI 없이 Supabase 도구로 적용했지만 (D53), **운영은 CLI `db push` 를 권합니다**: 파일 이름의 번호가 그대로 적용 기록이 되어 dev 와 같은 번호가 남습니다 (도구로 적용하면 적용한 시각이 새 번호가 되어 파일과 어긋남).

`homefarm.D` 폴더에서 (Node 20 이상, 설치 없이 `npx`):

```powershell
npx supabase login
```

```powershell
npx supabase link --project-ref <운영 ref>
```

- DB 비밀번호를 물으면 입력 (터미널에만).
- `link` 가 `supabase/config.toml` 을 요구하면 `npx supabase init` 을 먼저 하고, 생긴 `config.toml` 은 커밋 전에 Claude 와 함께 봅니다 (**확인 필요** — 이 PC 에 CLI 를 실행해 본 적 없음). Docker 는 `link`·`db push` 에 필요 없는 것으로 알고 있으나 **확인 필요**.

## 3. 마이그레이션 적용 (순서대로, 전부)

```powershell
npx supabase db push --dry-run
```

목록이 아래 10개와 같은지 본 뒤 `--dry-run` 없이 실행합니다.

| # | 번호 (시각) | 파일 | 내용 |
|---|---|---|---|
| 1 | 20261204073657 | `core_schema.sql` | 표 13개, RLS, 권한, 가입 트리거 |
| 2 | 20261204073700 | `storage_photos.sql` | 비공개 버킷 `photos` + 본인 폴더 정책 4개 |
| 3 | 20261204094106 | `shelf_scan_state.sql` | 스캔 상태, `save_shelf_state` |
| 4 | 20261205090712 | `record_groups.sql` | 기록 묶음 |
| 5 | 20261206030753 | `recoverable_delete.sql` | 휴지통, `restore_plant`, `latest_waterings` |
| 6 | 20261206053721 | `import_my_data.sql` | 내보낸 파일로 되살리기 |
| 7 | 20261206054131 | `import_my_data_column_defaults.sql` | 위 함수 보완 |
| 8 | 20261207104941 | `crop_group_shape.sql` | 작물 묶음·모양 열 |
| 9 | 20261209092140 | `place_kind.sql` | 장소 종류 |
| 10 | 20261209130050 | `workbench_kind_and_place_flow.sql` | 장소 흐름, `move_plants`. 파일 안의 주석 처리된 `update` (기존 행의 kind 바꾸기) 는 **실행하지 않음** — 운영은 빈 DB 라 바꿀 행이 없음 |

이후 새 마이그레이션은 **dev 에서 확인 → 커밋 → 소유자 승인 → 운영 `db push`** 순서입니다 (계획 §15-2). 되돌리기는 지우는 대신 "되돌리는 새 마이그레이션".

## 4. 운영에서 시험 (시험 사용자, 항상 롤백)

SQL Editor 에 아래 파일 내용을 그대로 붙여 넣고 실행합니다. 각 파일은 시험 사용자 A·B 를 만들고 끝에 전부 되돌립니다.

| 파일 | 기대 결과 (2026-12-10 dev) |
|---|---|
| `supabase/tests/rls_two_users.sql` | 48줄 전부 PASS |
| `supabase/tests/move_plants_two_users.sql` | 10줄 전부 PASS |
| `supabase/tests/shelf_state_two_users.sql` | 18줄 PASS + `leftover users other than real ones: 0` |

`FAIL` 또는 `UNEXPECTED` 가 한 줄이라도 있으면 멈추고 Claude 에게 결과를 붙여 주세요.

## 5. 스키마가 dev 와 같은지 (마이그레이션만으로 다시 지어지는지)

1. 운영 SQL Editor 에서 `supabase/scripts/schema_fingerprint.sql` 실행 → 결과 칸 하나를 복사해 `supabase/tests/fingerprints/prod_<날짜>.tsv` 로 저장 (스키마 정보만, 데이터·키 없음).
2. `node supabase/scripts/schema_compare.mjs supabase/tests/fingerprints/dev_2026-12-10.tsv supabase/tests/fingerprints/prod_<날짜>.tsv`
3. 기대: `DIFFERENT: function save_shelf_state(jsonb,jsonb,jsonb,uuid[],jsonb)` **한 줄만**. dev 에 적용된 함수 본문에는 파일에 있는 주석 3개가 빠져 있어서입니다 (주석을 빼면 글자까지 같음을 확인함, 동작 차이 없음). 다른 줄이 나오면 멈추고 Claude 에게.

이것이 "마이그레이션만으로 스키마가 다시 지어진다" 의 실제 증명입니다. 이 PC 에는 로컬 Postgres·Docker 가 없어서 2026-12-10 에는 dev 만 검사했습니다 (`--names`: dev 의 이름 있는 객체 386개 모두 마이그레이션에 적혀 있음, 함수 7개 본문 중 6개 일치·1개는 주석만 다름).

## 6. Storage

- 버킷 `photos` 는 2번 마이그레이션이 만듭니다 (비공개, 파일 하나 10 MB, JPEG·PNG·WebP, 본인 폴더만). 화면에서 따로 만들지 않습니다.
- Storage → Buckets 에 `photos` 가 **Private** 로 보이는지만 확인.

## 7. Auth 설정 (마이그레이션에 실리지 않음 — 화면에서)

| 위치 | 값 |
|---|---|
| Authentication → Sign In / Providers → **Email** | **끔** (D55: 운영은 카카오만) |
| Authentication → Sign In / Providers → **Custom Providers** → 추가 (OIDC) | 식별자 `kakao` (코드가 부르는 이름은 `custom:kakao`), Issuer `https://kauth.kakao.com`, Client ID = 카카오 **REST API 키**, Client Secret = 카카오 **클라이언트 시크릿**, Scopes `openid profile_nickname`, **이메일 없는 사용자 허용 켬** (D43, D54) |
| Authentication → Sign In / Providers → 새 사용자 가입 | 켬 (카카오 첫 로그인 = 가입) |
| Authentication → URL Configuration → Site URL | 운영 웹 주소 (Vercel, `web/DEPLOY.md`) |
| Authentication → URL Configuration → Redirect URLs | `<운영 웹 주소>/auth/callback` 하나만 (localhost 넣지 않음) |
| Settings → API Keys | publishable 키 → Vercel `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` / secret 키 하나 만들기 → Vercel `SUPABASE_SECRET_KEY` (Production, Sensitive) |

카카오 쪽 설정은 `docs/kakao_prod_checklist.md`.

## 8. 백업

- Database → Backups 에서 상태를 봅니다. Pro 는 매일 백업 (보관 기간은 화면에서 확인), PITR(시점 복구)은 추가 요금 옵션입니다. 무료는 받을 수 있는 백업이 없는 것으로 알고 있습니다 (**확인 필요**).
- 첫 실사용자 전: Pro + 매일 백업 확인. PITR 은 사용자가 늘면 다시 봅니다.

## 9. 끝나면

Claude 에게 알려 주시면: 적용 기록 (`list_migrations`) 이 위 10개와 같은지, advisor 경고, 4·5 결과를 함께 확인합니다.
