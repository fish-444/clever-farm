# 참고 저장소 alocasia-farm — 읽은 위치 (Step 1)

- 저장소: `https://github.com/fish-444/non-competitive`, 폴더 `alocasia-farm/`
- 복제 위치: `_ref/non-competitive/` (git 제외, 읽기 전용)
- **읽은 커밋: `df594ffe2350d87c10367b1024111faea20cb1d3`** (2026-09-09)
- 설치 스크립트(`install.ps1`, `install.bat`)는 실행하지 않았습니다. `farm_env.*` 파일은 복제본에 없습니다(그쪽 `.gitignore` 대상).
- Step 1에서는 아무것도 옮기지 않았습니다. 옮기는 것은 Step 2입니다.

## 코드 위치 (`alocasia-farm/main.py`)

| 무엇 | 줄 | 메모 |
|---|---|---|
| `NON_LEAF`, `CANOPY_CLASSES` | 640, 644 | 잎이 아닌 클래스 목록, canopy 클래스 |
| `_stage` | 647 | 클래스 이름 → 잎 단계 |
| `_center`, `_span`, `_contains` | 775, 779, 784 | 박스 도우미 |
| `CANOPY_MARGIN` (기본 0.5) | 956 | 환경변수로 바꿀 수 있음 |
| `_dist_to_box` | 971 | 점에서 박스까지 거리 |
| `_covered_by` | 978 | 잎 박스가 캐노피에 덮인 비율 |
| `CANOPY_NESTED_IN` (기본 0.8) | 992 | |
| `_nested_pairs` | 995 | 캐노피 안에 들어앉은 캐노피 |
| **`_canopy_owner`** | 1011–1031 | 겹친 캐노피 중 임자 정하기 |
| `group_by_canopies_indexed` | 1057 | 탑뷰 경로(캐노피 전부). 이 흐름에서는 쓰지 않음 |
| `LEAF_FOCUS_MIN` (기본 0.35), `_sharpness`, `_drop_out_of_focus` | 1123, 1126, 1144 | 초점 필터 |
| **가운데 포기 선택 `focus_on_center_canopy`** | 1160–1207 | 호출: 1705, 1708 |
| `BOX_COLORS` | 1588 | 오버레이 색 |
| **오버레이 `_draw_boxes`** | 1592–1618 | 호출: 1717 |

그 밖: `providers/__init__.py` 53줄 `Detector` 프로토콜(`detect(image) -> (boxes_px, img_area_px)`), `providers/local_yolo.py` 10–28줄 `LocalYoloDetector`.

## 관련 테스트 (`alocasia-farm/test_grouping.py`)

| 테스트 | 줄 |
|---|---|
| `test_a_canopy_sitting_inside_another_keeps_its_own_leaves` | 152 |
| `test_only_the_center_plant_survives_in_a_closeup` | 328 |
| `test_a_leaf_just_outside_the_center_canopy_still_counts` | 342 |
| `test_a_closeup_drops_leaves_of_a_canopy_nested_inside_the_center_one` | 349 |
| `test_both_paths_share_the_same_ownership_rule` | 367 |
| `test_a_far_leaf_is_dropped_even_without_a_neighbour_canopy` | 384 |
| `test_the_canopy_holding_the_center_wins_over_a_closer_one` | 390 |
| `test_without_an_image_the_focus_check_is_skipped` | 450 |
| `test_without_a_canopy_nothing_is_dropped` | 456 |
| `test_topview_keeps_every_canopy_while_a_closeup_keeps_one` | 462 |

`test_vision_postprocess.py` 236줄도 `_canopy_owner` 를 직접 부릅니다.

## Step 2에서 정해야 할 것 (코드를 읽고 알게 된 것)

1. **초점 필터.** `focus_on_center_canopy` 는 위치 규칙 뒤에 초점 필터를 한 번 더 겁니다(가장 또렷한 잎의 0.35배보다 흐린 잎을 버림). COMMON §2.1 표에는 없는 동작입니다. 같이 옮길지 뺄지 소유자가 정해야 합니다.
2. **탐지 좌표계.** 박스가 사진 픽셀이 아닐 수 있어(워크플로가 크기를 줄임) `det_w`, `det_h` 를 면적에서 되돌려 씁니다(1701–1704줄). 우리 모델은 사진 픽셀로 내면 이 변환이 필요 없습니다.
3. **`analysis/OVERLAP.md` 의 점수 방식**(색 30 % + 공간 70 %)은 조언으로만 기록되고 배정을 바꾸지 않습니다(`_note_association_advice`, 1034줄). 임자는 `_canopy_owner` 가 정합니다. 옮길 대상은 `_canopy_owner` 쪽입니다.
4. `_draw_boxes` 는 520 px 썸네일에 그립니다. 라벨 페이지용 크기는 Step 2에서 정합니다.
