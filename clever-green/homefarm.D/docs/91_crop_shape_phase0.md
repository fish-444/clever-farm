# 작물 2단계 등록 + 3D 모양 20종 — Phase 0 조사 (2026-12-07)

지시서: 소유자님이 붙여 넣은 "two-step crop registration + 20 3D shape presets" (2026-12-07).
이 문서는 조사, 매핑 초안, 이전 계획, 열린 선택만 담습니다. 아직 코드와 DB는 바꾸지 않았습니다.

## 1. 작물 데이터가 있는 곳

| 층 | 위치 | 지금 하는 일 |
|---|---|---|
| DB | `plants.crop` (text, null 허용, 기본값 없음) — `supabase/migrations/20261204073657_core_schema.sql`, `20261204094106_shelf_scan_state.sql` | `crops.json`의 id(alocasia, foliage_other, tomato, lettuce, succulent, perilla)를 저장. null이면 "종류 확인 필요" |
| DB | `plants.status` (active/archived) | **보관 상태**다. 식물 상태가 아님. 그래서 새 필드는 `plant_status`로 따로 둔다 |
| DB 쓰기 | RPC `save_shelf_state(p_plants …)` — 최신 정의는 `20261206030753_recoverable_delete.sql` | 브라우저가 식물 목록을 통째로 upsert. 새 열은 여기에 넣어야 저장됨 |
| DB 내보내기 | `import_my_data` 마이그레이션, `web/lib/account/` (EXPORT_TABLES, restore) | 백업과 복원. 새 열이 그대로 따라가는지 확인해야 함 |
| API | `api/scan_engine.py` | 선반 스캔 결과에 `crop_type: "other"`, `crop_prob: null`(D74). **D에는 식물 생성·수정 API가 없다.** 식물은 브라우저가 Supabase로 직접 저장 |
| 계약 | `web/lib/scan/contract.ts` | `crop_type`과 `crop_prob`은 스캔 계약에만 있고, 식물 필드는 `crop` |
| 웹 설정 | `web/lib/scan/crops.json`, `crops.ts` | 6개 평면 목록, `cropLabel`, `cropShort`, `cropFromContract` |
| 웹 로직 | `web/lib/scan/logic.ts` | crop이 null이면 needs_check. `autoName`이 "알로카시아 1"처럼 이름을 만듦. 작물 선택 액션 `{kind:"crop"}`, `updatePlant(patch.crop)` |
| 웹 화면 | `components/scan/sheets.tsx` (작물 고르기 버튼, 편집의 select), `scan-result.tsx`, `greenhouse-view.tsx` (라벨) | 등록과 편집 화면 |
| 물주기 | `web/lib/records/watering.ts`, `water-profile.json` (`profile_crops: ["alocasia"]`) | 알로카시아(또는 알 수 없는 crop)만 잠정 프로필을 받음. **작물 체계를 바꾸면 이 판단 기준도 옮겨야 함** |
| 기록 | `components/records/records-view.tsx` (`CROP_IDS`) | 물주기 계산에 넘김 |
| 3D | `mockup/viewer3d.js` (three r128) → `web/public/demo/viewer/`로 복사, `components/scan/viewer-3d.tsx` | `BUILD[pl.crop]`로 모양 6종(bostonfern, alocasia, tomato, lettuce, succulent, perilla). 없으면 alocasia. `greenhouse-view`는 crop이 null일 때 `"alocasia"`를 넘김 |
| 3D 크기 | `ViewerPlant.canopy` (선택) | 화분 반지름만 정함. 지금 `greenhouse-view`는 canopy를 넘기지 않아서 모두 기본 크기 |
| 측정 | `web/lib/records/measure.ts` | C에 `crop: null` 보냄. 바꿀 것 없음 |

지시서의 "real-size grid work"에서 쓰는 canopy 폭·높이를 D 코드에서 찾지 못했습니다. 아래 열린 선택 5번을 보세요.

## 2. 매핑 파일 초안

`web/lib/scan/crop_shape_map.json` (초안, 소유자님이 고칠 것)

- groups 6개: key, 한국어 이름, 색 hex, 기본 모양, 순서. 열매채소·꽃은 `accent`(빨간 열매, 분홍 꽃)를 하나 더 둠
- shapes 20개 (기본 6 + 예외 14), 이름 165개 (한국어와 영어). 관엽 자동완성 첫 줄은 알로카시아
- 확인한 것: 모양 20개가 서로 다름, 그룹마다 기본 모양 하나, 공백과 대소문자를 빼고 비교해도 이름이 겹치지 않음
- 색은 제안값: 관엽 #2f6b3f, 잎채소 #8cc66a, 열매 #4f8a3c와 #d8473a, 다육 #7fa39a, 꽃 #4e8a55와 #e58fb2, 기타 #9a9d98

## 3. 이전 건수 (Supabase clever-green-dev, 2026-12-07, 삭제되지 않은 식물)

| 지금 crop | 수 | 바뀔 값 |
|---|---|---|
| `alocasia` | 6 | foliage, 알로카시아, list, broad_leaf, auto |
| `foliage_other` | 1 | foliage, crop_name null, broad_leaf, auto |
| `other` / null | 0 | (규칙만: 미정, unknown_cone) |
| 그 밖의 값 (tomato 등) | 0 | 규칙 제안: tomato→fruit_veg/토마토/bush_fruit, lettuce→leafy_veg/상추/rosette, succulent→succulent/다육이/compact_rosette, perilla→leafy_veg/깻잎/upright_herb |

데모 픽스처(`mockup/demo/shelf_scan_fixture.json`)의 식물도 모두 alocasia라서 같은 규칙으로 바꿉니다.

## 4. 이전 계획 (승인 후)

1. 마이그레이션 하나:
   - 열 추가: `crop_group`, `crop_name`, `crop_name_source`, `shape_key`, `shape_source`, `plant_status`, `status_source`
   - 값 제한: `crop_group`은 그룹 6개, `*_source`는 정해진 값
   - 기존 `crop` 값으로 채우기 (3절 표)
   - `save_shelf_state` RPC가 새 열도 저장하게 다시 정의
2. 적용 전에 건수를 다시 세서 보고하고, 적용 후 같은 건수가 나오는지 확인
3. `crop` 열은 남긴다 (2번 선택)

## 5. 열린 선택 (결정 필요)

1. **"아직 안 고름"을 어떻게 저장할지**
   - (a) `crop_group` null = 확인 필요, 화면과 3D에서는 기타 / unknown_cone으로 보임 ← 추천
   - (b) 지시서 문구대로 `other`로 저장

   (b)를 고르면 소유자님이 이끼를 "기타"로 직접 고른 경우와 아직 고르지 않은 경우가 구별되지 않습니다.
2. **옛 `crop` 열**
   - (a) 남겨 두고 새 필드에서 계산해 같이 씀. 물주기를 옮긴 뒤 다음 단계에서 지움 ← 추천
   - (b) 지금 지움
3. **물주기 잠정 프로필을 받을 기준**
   - (a) crop_name이 알로카시아 별칭과 맞을 때. 지금 동작과 같음 ← 추천
   - (b) shape `broad_leaf`
   - (c) 그룹 관엽 전체
4. **`shape_key` 값 제한 위치**
   - (a) DB는 그룹만 제한하고 모양은 웹이 매핑 파일로 검사. 모양을 추가해도 마이그레이션이 필요 없음 ← 추천
   - (b) DB에서도 20개로 제한
5. **3D 크기**
   - (a) `plants.latest.canopy_cm` (W-P 측정값)이 있으면 쓰고, 없으면 기본 크기 ← 추천
   - (b) 이번에는 지금처럼 기본 크기만

   지시서가 말하는 기존 real-size grid 작업이 따로 있다면 위치를 알려 주세요.
6. **`plant_status` 입력 방식**
   - (a) 자유 입력 ← 추천. 기존 상태 목록이 없음
   - (b) 짧은 고정 목록 (예: 건강 / 관찰 / 아픔)
7. **"API 테스트"**
   - D에는 식물 API가 없어서 `logic.test.ts`의 웹 로직 테스트와 `supabase/tests`의 SQL 테스트로 대신하고, pytest는 기존 것만 돌립니다 ← 추천
8. **자동 이름 (`autoName`)**
   - crop_name이 있으면 "알로카시아 1"처럼 짓고, 없으면 그룹 이름으로 "관엽식물 1"처럼 짓습니다 ← 추천
9. **3D 색**
   - 지금 모양은 녹색 여러 톤을 섞습니다. 결정 4("그룹 색 고정")에 맞춰 그룹 색 하나에 밝기만 조금 달리합니다 ← 추천
   - 기존 6개 모양은 재사용합니다: bostonfern → fern, alocasia → broad_leaf, tomato → bush_fruit, lettuce → rosette, succulent → compact_rosette, perilla → upright_herb

## 6. Phase 1 결과 (2026-12-07, 소유자 "추천대로")

9가지 모두 추천대로 만들었습니다. 결정 기록은 `docs/decisions.md` D83입니다.

- DB: `supabase/migrations/20261207104941_crop_group_shape.sql`을 dev DB에 적용했습니다. 적용 전후 건수가 같았습니다(알로카시아 6, 관엽 이름 없음 1).
- 화면: `web/components/scan/crop-picker.tsx`에 2단계 선택과 모양 미리보기를 두었고, 확인 필요 시트와 수정 시트에서 함께 씁니다. 수정 시트에는 상태 입력이 있고, 식물 목록에 "상태 · …"가 보입니다.
- 3D: 범례(`viewer-3d.tsx`)를 붙였고 모양 20종을 `mockup/viewer3d.js`에 넣었습니다. 확인 그림은 `docs/img/shapes_sheet.png`(기본 크기)와 `shapes_sheet_3cm.png`(모두 3cm, 5cm로 그림)입니다.
- 남은 것:
  - 작은 식물: D84에서 최소 14cm로 그리게 했다가, D85에서 소유자님 지시로 5cm로 바꿨습니다. `shapes_sheet_3cm.png`는 측정 3cm를 5cm로 그린 그림입니다.
  - 등록 화면의 미리보기는 같은 3D 코드로 그린 작은 그림이고, 돌려 볼 수는 없습니다. 3D 보기를 하나만 띄우는 구조 때문입니다.
