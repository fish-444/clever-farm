# 데이터 형식

기준: `CLI_PROMPT_HOMEFARM_C_PHONE_00_COMMON_2026-11-23.md` (rev 6) §3. 경로는 `config/config.json` 의 `paths` 에 있습니다.

## 폴더

```
data/phone/<session_id>/raw/            원본 사진 (절대 수정하지 않음)
data/phone/<session_id>/photos.csv      사진 한 장에 한 줄 (사람이 씀)
data/phone/<session_id>/photos_meta.json  ingest가 씀
data/phone/<session_id>/proposals/      모델 출력 (사람의 답이 아님) — Step 2
data/roboflow/<export_id>/              Roboflow 웹사이트에서 손으로 내보낸 데이터셋
data/labels/<task>/human/               사람의 답만 — Step 2
data/features/leaf_features.csv         Step 3
data/features/plant_summary.csv         Step 3
data/features/truss_log.csv             Step 5
models/registry.json                    모델 등록부 (지금은 빈 목록)
runs/<run_id>/CONTRACT.md               실행 전에 선언한 통과 기준
```

- 분석은 `raw/` 를 직접 읽습니다. EXIF 방향만 적용하고 `raw/` 에는 아무것도 쓰지 않습니다.
- 모델 제안(`proposals/`)과 사람의 답(`human/`)은 다른 파일입니다.
- `data/`, `runs/`, `models/*.pt`, `_ref/` 는 git에 넣지 않습니다(`.gitignore`).

## `photos.csv`

머리글 한 줄 + 사진 한 장에 한 줄. `new_session` 이 머리글을 만들어 줍니다.

| 열 | 필수 | 값 |
|---|---|---|
| `photo_id` | 예 | `raw/` 안의 파일 이름(확장자 생략 가능). 세션 안에서 겹치면 안 됩니다. |
| `date_time` | | 촬영 일시 |
| `phone_model` | | 폰 기종 |
| `plant_id` | 예 | `tom_01`…, `alo_01`… |
| `crop` | 예 | `tomato` \| `foliage` |
| `cultivar` | 관엽 | 품종 이름 (토마토: 품종명 또는 빈칸) |
| `group` | 관엽 | `variegated` \| `non_variegated` (토마토: `n/a` 또는 빈칸 → `n/a` 로 읽음) |
| `distance_cm` | | 대략의 거리 |
| `light` | | `lamp` / `window` / `mixed` |
| `notes` | | 메모 |

인코딩: UTF-8(BOM 있어도 됨) 또는 cp949.

## `photos_meta.json`

`phone_analysis.ingest` 가 씁니다. 다시 돌리면 새로 씁니다(사람이 고치는 파일이 아님).

```json
{
  "session_id": "...",
  "ingested_at": "2026-11-24T10:30:00+09:00",
  "photos": [
    {
      "photo_id": "IMG_2101.jpg", "row": 2, "plant_id": "tom_01",
      "file": "raw/IMG_2101.jpg",
      "status": "ok", "reason": null,
      "format": "JPEG", "width": 3024, "height": 4032,
      "exif_orientation": 6, "sha256": "...",
      "exif": {
        "make": null, "phone_model": null, "date_time_original": null, "lens_model": null,
        "focal_length_mm": null, "focal_length_35mm": null, "exposure_time_s": null,
        "f_number": null, "iso": null, "white_balance_mode": null
      }
    }
  ],
  "unlisted_files": []
}
```

(위 숫자는 모양을 보여 주는 예시입니다.)

- `width`, `height`: **EXIF 방향을 적용한 뒤**의 크기(픽셀).
- `status`: `ok` \| `missing`(파일 없음) \| `unreadable`(열 수 없음). `ok` 가 아니면 `reason` 에 이유가 있고, 그 줄은 빠지지 않고 그대로 남습니다.
- `row`: `photos.csv` 의 줄 번호(머리글이 1).
- `exif.white_balance_mode`: `auto` \| `manual`. EXIF에 없는 값은 `null`.
- `unlisted_files`: `raw/` 에 있지만 `photos.csv` 에 없는 파일.

## `config.json` 의 `cultivars`

```json
"cultivars": {
  "<품종 이름>": {"group": "variegated", "crop": "foliage", "first_seen": "<session_id>"}
}
```

처음엔 비어 있고, ingest가 사진에서 배워 채웁니다. 토마토 품종은 `group` 이 `n/a` 입니다.

## 제안 파일 `proposals/<task>/<사진>.json` (Step 2)

`phone_analysis.propose` 가 씁니다. 폰 세션은 `data/phone/<session_id>/proposals/`, Roboflow export는 `data/roboflow/<export_id>/proposals/` 아래입니다. 같은 이름의 `.png` 는 오버레이 그림입니다.

| 키 | 내용 |
|---|---|
| `schema`, `task`, `kind` | `proposal-1`, 작업 이름, 항상 `model_proposal` |
| `key` | `<source_id>__<사진 이름>`. 사람의 답 파일 이름과 같음 |
| `source` | `kind`(phone \| roboflow), `id`, `photo_id`, `image`(소스 폴더 기준 경로), `roboflow`(export 이름, export 버전, split, 이미지 id, 파일 이름) |
| `photo` | `plant_id`, `crop`, `group`, `cultivar`, `date_time`, `tray_pos`, `source_tag`, `photo_class`, `view`, `tray_id`, `tray_group` (`photos.csv` 에서. Roboflow 이미지는 전부 null) |
| `img_size` | `[폭, 높이]` 픽셀, EXIF 방향 적용 뒤 |
| `provider` | 모델 이름, 가중치 sha256, `public_untuned`, 걸린 시간(초). 폰 알로카시아 사진은 `regions`: `per_canopy_box` 또는 `whole_photo_no_human_canopy` |
| `centre_plant` | 고른 캐노피의 id, `flag`(`no_canopy_all_counted` 또는 null), `mode`(분석 범위), `mode_source`(`cli` \| `dev_override` \| `mode_by_class` \| `photo_class_unknown`), 쓴 값 |
| `objects[]` | `id`, `cls`(canopy \| leaf \| leaflet \| truss), `stage`, `box` `[x1,y1,x2,y2]`, `polygons`(다각형 목록 또는 null), `score`, `origin`, `centre_plant` `{kept, reason, canopy_id, is_centre}`. 캐노피 상자 안에서 만든 마스크에는 `region`(그 캐노피의 사람 답 id), 사람 답에서 온 캐노피에는 `human_id` |

`reason`: `other_canopy`(다른 포기의 캐노피), `in_other_canopy`(다른 포기 것), `far_from_centre_canopy`(가운데 캐노피에서 멂), `out_of_focus`(초점 필터).

## 사람의 답 `data/labels/<task>/human/<key>.json` (Step 2)

라벨 페이지의 저장만 씁니다. 사진 한 장에 파일 하나.

| 키 | 내용 |
|---|---|
| `schema`, `task`, `key` | `human-1`, 작업 이름, 제안과 같은 key |
| `source`, `photo`, `img_size` | 제안에서 그대로 |
| `done` | 이 사진을 끝냈는지. 내보내기는 `true` 인 사진만 씀 |
| `no_truss_visible` | `tomato_boxes`: 화방이 안 보임 |
| `photo_group` | `foliage_leaf_mask`: "사진 전체 같은 그룹"의 값. `photos.csv` 에 그룹이 있으면 그 값이 처음 값 |
| `objects[]` | `id`, `cls`, `stage`, `box`, `polygons`, `verdict`, `from_proposal`(제안의 id 또는 null), `edited`. `foliage_leaf_mask` 의 캐노피에는 `canopy_group`(variegated \| non_variegated \| null), `group_source`(owner_canopy \| owner_photo_shortcut \| null), `cultivar` |

그룹은 캐노피마다 사람이 정합니다(추가 지시 A3). 잎은 자기를 가진 캐노피의 그룹을 따릅니다. 캐노피에 값이 없고 `photo_group` 이 있으면 그 값(`owner_photo_shortcut`)으로 읽습니다.

`verdict` 값:
- 공통: `accept`(제안 그대로), `drawn`(직접 그림), `reject`(제외)
- `tomato_leaf_check`: `whole_leaflet`, `merged`, `fragment`, `not_a_leaf`
- `foliage_leaf_mask`: `redraw`(다시 그림), `merge`(합친 새 마스크), `merged_into`(합쳐져 없어진 원본), `split`(나눠서 없어진 원본)

내보내기에서 빠지는 것: `reject`, `merged_into`, `split`, `not_a_leaf`, 그리고 판정이 없는 것.

## 그 밖의 Step 2 파일

```
data/labels/<task>/page/index.html, data.js     label_page 가 만듦 (다시 만들 수 있음)
data/labels/<task>/export/...                    export_labels 가 만듦 (다시 만들 수 있음)
data/labels/split_proposal.json                  split 이 만듦 (제안일 뿐)
models/sam2.1_hiera_base_plus.pt                 공개 SAM 가중치 (git 제외)
```

## `photos.csv` 의 선택 열 (필요한 세션에만)

| 열 | 내용 |
|---|---|
| `source` | 폰 원본이 아닌 파일일 때 그 종류. 예: `cropped_square_copy` (토마토 트레이 사본, 결정 C25) |
| `tray_pos` | 트레이 사진의 자리 번호(1–9). 포기가 아니라 이 번호로 학습/채점을 나눕니다(결정 C28). 1·2·3, 4·5·6, 7·8·9는 각각 한 트레이의 겹치는 세 장이라 묶음째로만 나눕니다 |

| `photo_class` | 사진 분류: `tomato_individual`, `tomato_whole`, `foliage_individual`, `foliage_whole`. 분석 범위를 고릅니다(README "분석 범위"). 사진 분류 결과(`data/sorted/manifest.csv`)에서 가져옵니다. 빈칸이면 `centre_only` |
| `view` | 사진 분류 결과의 `view`. 지금은 전부 빈칸 |
| `phone_make` | EXIF의 제조사 |
| `tray_id` | 트레이 사진 파일 이름의 끝 번호(1–9). `tray_pos` 와 같은 값이고, COMMON §3(rev 6)의 이름입니다 |
| `tray_group` | 그 번호가 속한 트레이(1–3). `thresholds.split.tray_pos.groups` 에서 계산 |

이 열들이 없는 세션은 그대로 읽힙니다(빈칸으로 봄). 제안과 사람의 답의 `photo` 블록에는 `tray_pos`, `source_tag`, `photo_class`, `view`, `tray_id`, `tray_group` 으로 들어갑니다.

위 다섯 열(`photo_class`, `view`, `phone_make`, `tray_id`, `tray_group`)은 `catch_up` 이 추가하고 채웁니다. **이미 값이 있는 칸은 바꾸지 않습니다.** 사진은 파일의 sha256으로 사진 분류 결과와 맞춥니다. 분류가 네 가지 중 하나가 아닌 사진(`unlabelled`, `other`)은 빈칸으로 둡니다.

```
python -m phone_analysis.catch_up --config config/config.json --session <session_id> [--dry-run]
```

파일 이름에서 값을 읽어 채우는 명령(토마토 트레이):

```
python -m phone_analysis.fill_photos_csv --config config/config.json --session tomato_tray_2026-10 --crop tomato --plant-id unknown ^
  --phone-model unknown --source-tag cropped_square_copy --name-regex "^(?P<series>S\d+)_(?P<date>\d{8})_(?P<time>\d{4})_(?P<tray_pos>\d)_IMG_\d+$"
```

`date`·`time` 은 `date_time` 으로, `series`(S01–S10)는 `notes` 로 들어갑니다.

## `photos.csv` 의 예외: 누구인지 모르는 포기

예전 사진처럼 포기를 구분할 수 없으면 `plant_id` 를 `unknown` 으로 적습니다(결정 C13).
- `crop = foliage`, `plant_id = unknown` 인 줄은 `cultivar` 와 `group` 을 비워도 됩니다.
- 그룹은 라벨 페이지에서 지정합니다(Roboflow 이미지와 같은 방식).
- 교차검증에서 **학습 전용**입니다. 어느 겹에서도 검증 쪽에 들어가지 않습니다.
- `python -m phone_analysis.fill_photos_csv --config config/config.json --session <id> --crop foliage --plant-id unknown` 이 `raw/` 의 파일마다 한 줄씩 채워 줍니다(이미 있는 줄은 건드리지 않음).

## `data/features/leaf_features.csv` (Step 3)

잎 하나·사진 하나에 한 줄. `phone_analysis.features` 가 씁니다. 같은 세션을 같은 마스크 출처로 다시 돌리면 그 줄들을 바꿔 씁니다.

| 열 | 내용 |
|---|---|
| `session_id`, `photo_id`, `date_time`, `photo_class`, `phone_make`, `phone_model`, `plant_id`, `crop`, `tray_id`, `tray_group`, `cultivar`, `group`, `leaf_id` | 어느 잎인지(COMMON §3의 수준별 ID). `foliage_whole` 사진은 `plant_id` 빈칸. `tray_*` 는 트레이 사진만 |
| `canopy_group`, `group_source`, `leaf_model` | 이 잎을 가진 canopy의 그룹과 그 출처(알로카시아); 맡는 모델. 알로카시아의 `group` 은 `canopy_group` 과 같은 값 |
| `leaf_stage` | shoot \| mature \| old \| 빈칸 |
| `canopy_id`, `is_centre` | 이 잎이 속한 canopy의 id(없으면 빈칸)와, 그 canopy가 사진 가운데 포기인지. `plant_id` 는 가운데 포기의 잎에만 `photos.csv` 값이 들어가고 나머지는 `unknown` |
| `kept` | `kept` 또는 `dropped:<이유>`. 버린 잎은 줄과 이유만 남고 **값은 전부 빈칸**. 분석 범위가 `all_canopies` 면 어느 canopy에든 속한 잎은 `kept`, `centre_only` 면 가운데 포기의 잎만 `kept` (rev 1에서는 이 열 이름이 `centre_plant` 였음) |
| `mask_source`, `model_name`, `model_version`, `model_status` | `human` 또는 `model`. 모델이면 등록부의 이름·버전, 상태(`unscored` \| `passed_gate` \| `below_gate`) |
| `colour_level`, `analysis_mode` | 항상 `uncorrected`; 이 줄을 만든 분석 모드 |
| `area_px`, `area_frac`, `length_px`, `width_px`, `aspect`, `perimeter_px`, `convex_area_px`, `solidity`, `eccentricity`, `orientation_deg`, `circularity` | 정리한 마스크의 모양. 픽셀 단위. `area_frac` = 면적 / 이미지 면적, `aspect` = 길이 / 폭, 원형도 = 4πA/P², `solidity` = 면적 / 볼록 껍질 면적 |
| `centroid_x`, `centroid_y`, `dist_from_canopy_centre_px`, `dir_from_canopy_centre_deg`, `dist_from_image_centre_frac` | 무게중심(사진 좌표), canopy 상자 중심에서의 거리와 방향, 사진 중심에서의 거리(반대각선 대비). 렌즈 왜곡은 가장자리로 갈수록 커지는데, 고치지 않고 이 값을 적어 둔다 |
| `area_px_raw`, `area_px_clean`, `length_px_raw`, `length_px_clean` | 정리 전과 후. 열림은 잎 끝 같은 가는 부분을 깎으므로 둘 다 적는다 |
| `R_` `G_` `B_`, `hsv_h_` `hsv_s_` `hsv_v_`, `L_` `a_` `b_` `C_` `h_` + `mean` `std` `med` `p10` `p90` | 잎 전체의 RGB, HSV, CIE L\*a\*b\*(채도 C\*, 색상각 h°) 통계. 색상각은 원형 통계. `b_`(Lab b\*)와 `B_`(파랑)는 대소문자만 다르니 주의 |
| `r_norm_` `g_norm_` `b_norm_`, `exg_` `exr_` `gli_` `vari_` `ngrdi_` + `mean` `std` | 정규화 rgb와 식생 지수 |
| `pattern_*`, `green_*` | 무늬종에서 무늬(옅은 부분)와 초록 부분을 나눴을 때의 같은 통계 |
| `pattern_fraction` | 무늬 부분의 픽셀 비율 |
| `a_rel`, `b_rel`, `g_rel`, `exg_rel` | 이 잎의 값 − 같은 사진에서 같은 canopy 잎들의 중앙값 |
| `n_px_colour`, `excluded_edge_px`, `excluded_glare_px`, `excluded_clipped_px`, `excluded_dark_px` | 색을 잰 픽셀 수와 규칙별로 뺀 픽셀 수 |
| `hist_hsv_h`, `hist_a`, `hist_b` | 고정 칸 히스토그램. `개수;개수;…` 문자열 |
| `glcm_contrast`, `glcm_energy`, `glcm_homogeneity`, `glcm_correlation` | GLCM 질감. 단계·거리·각도는 `CONTRACT.md` 에 있음 |
| `flags` | `single_tone`, `variegation_split_assumed`, `glare_rule_clipped_only`, `multi_part`, `cleanup_change_large`, `trichome_grey`, `group_missing`, `no_canopy_all_counted`, `no_usable_pixels` |
| `value_status`, `run_id` | 항상 `estimate`; 값을 선언한 `runs/<run_id>/CONTRACT.md` |

mm나 cm²는 어디에도 없습니다.

## `data/features/photo_quality.csv` (Step 3 rev 2)

사진 한 장에 한 줄. **기록만 합니다.** 이 값으로 사진을 빼거나 고치거나 순위 매기지 않습니다.

| 열 | 내용 |
|---|---|
| `source_format`, `source_profile`, `profile_converted`, `source_bit_depth`, `width`, `height` | 원본 형식, 내장 색 프로파일 이름, sRGB로 변환했는지, 원본 비트 수, 크기 |
| `photo_class`, `phone_make`, `phone_model` | 사진 수준의 ID(COMMON §3). `photos.csv` 값, 없으면 EXIF |
| `lens_model`, `focal_length_mm`, `focal_length_35mm`, `iso`, `exposure_time_s`, `f_number`, `white_balance_mode`, `date_time_original` | EXIF. 없으면 빈칸 |
| `brightness_mean`, `brightness_std`, `brightness_hist` | 회색 채널의 밝기와 고정 칸 히스토그램 |
| `clipped_low_share`, `clipped_high_share` | 어느 채널이든 0인 픽셀, 255인 픽셀의 비율 |
| `glare_share` | 반사광(V 높고 S 낮음) 픽셀의 비율 |
| `blur_laplacian_var` | 라플라시안 분산. 작을수록 흐림 |
| `noise_std_background`, `background_px` | canopy 상자 바깥의 회색 표준편차. canopy가 없으면 빈칸 |
| `illuminant_r/g/b`, `illuminant_label` | 사진 전체의 평균 색(grey-world). `estimate_grey_world`. 기준색이 아니고 아무것도 보정하지 않음 |
| `flags` | `profile_assumed_srgb`(프로파일이 없어 sRGB로 봄), `profile_unreadable_assumed_srgb` |

sRGB 작업 PNG는 `data/work/<session_id>/srgb/<사진>.png` 에 있습니다. `raw/` 에서 언제든 다시 만들 수 있습니다.

## `data/features/canopy_features.csv` (Step 3, 추가 지시 D)

사진 하나·canopy 하나·마스크 출처 하나에 한 줄. canopy는 **상자**로 다룹니다(마스크 없음).

| 열 | 내용 |
|---|---|
| `session_id`, `photo_id`, `date_time`, `photo_class`, `phone_make`, `phone_model`, `crop`, `plant_id`, `canopy_id`, `is_centre`, `tray_id`, `tray_group` | 어느 canopy인지(COMMON §3의 수준별 ID). `plant_id` 는 포기를 아는 사진의 가운데 canopy에만 있고, `foliage_whole` 과 옆 포기는 빈칸 |
| `kept` | `kept` 또는 `dropped:not_centre`(`centre_only` 범위에서 가운데가 아닌 canopy). 버린 canopy는 줄만 남고 값은 비움 |
| `canopy_group`, `group_source` | 라벨 페이지에서 사람이 정한 그룹과 그 출처. 토마토는 빈칸 |
| `leaf_model` | 이 canopy의 잎 마스크를 맡는 모델: `h2_tomato`, `foliage_variegated`, `foliage_non_variegated`. 그룹이 없으면 빈칸 |
| `box_x1` … `box_y2`, `area_px`, `area_frac` | 상자와 그 넓이(픽셀, 이미지 대비 비율) |
| `dist_from_image_centre_frac`, `overlap_px` | 이미지 중심까지의 거리(대각선 절반 대비), 다른 canopy 상자와 겹친 넓이 |
| `leaf_count`, `leaf_union_area_px` | 값을 낸 잎 수, 그 잎들 넓이의 합 |
| `baseline_area_px` | 알로카시아만: 상자 안에서 ExG가 Otsu 문턱보다 큰 픽셀 수. **비교용**이고 모델 마스크를 대신하지 않습니다. 토마토는 빈칸 |
| 색 통계(`L_med` 등 잎 줄과 같은 이름), `n_px_colour` | 이 canopy에서 값을 낸 잎들의 측정 픽셀을 모두 합친 것의 통계 |
| `truss_count_visible`, `area_ratio_first`, `leaf_count_diff_first`, `dE_first_uncorrected`, `dE_prev_uncorrected` | 지금은 항상 빈칸 |
| `change_reason` | 변화 값이 빈칸인 이유: `snapshot_no_plant_id`(`foliage_whole`), `in_plant_summary`(포기를 아는 canopy — 값은 `plant_summary.csv` 에), `plant_unknown` |
| `flags` | `group_unknown`(알로카시아 canopy에 그룹이 없음: 잎 줄이 없고 색 값도 없음), `no_leaf_masks` |

## `data/features/plant_summary.csv` (Step 3)

**`plant_id` 가 있는 포기만** 나옵니다: 포기 하나·세션 하나·마스크 출처 하나에 한 줄(`canopy_id` 빈칸, `is_centre = true`). 옆 포기, `plant_id = unknown` 인 사진, `foliage_whole` 사진의 canopy는 여기에 없고 `canopy_features.csv` 에 있습니다(추가 지시 D6).

| 열 | 내용 |
|---|---|
| `canopy_id`, `is_centre` | 위 설명대로 |
| `photo_class`, `phone_make`, `tray_id`, `tray_group` | 수준별 ID(COMMON §3). 그 포기 사진들의 값 |
| `leaf_count_keep_reason` | `leaf_count_keep` 가 빈칸인 이유(`plant_unknown`) |
| `photos`, `leaves_used` | 쓴 사진 수, 색 값을 낸 잎 수 |
| `L_med` `a_med` `b_med` `C_med` `h_med`, `pattern_fraction_med` | 남은 잎들의 중앙값(무늬 분리가 된 잎은 초록 부분) |
| `removed_min_area`, `removed_elongation`, `removed_border`, `removed_low_score` | 필터별로 뺀 마스크 수 |
| `dropped_centre_plant` | 가운데 포기가 아니라서 버린 잎 수 |
| `leaf_count`, `leaf_count_keep`, `manual` | 사진별 남은 잎 수의 최댓값; 줄어들지 않는 누적값; 항상 false |
| `phone_model`, `light` | 그 포기 사진들의 값. 섞여 있으면 `mixed` |
| `dE_prev_uncorrected`, `dE_prev_session`, `dE_reason` | 같은 포기의 바로 앞 세션과의 ΔE2000. 비교할 수 없으면 빈칸과 이유(`no_previous_session`, `phone_model_differs`, `phone_model_unknown`, `light_differs`, `light_unknown`, `model_version_differs`, `plant_unknown`) |
| `dE_first_uncorrected`, `leaf_count_diff_first`, `first_session`, `first_reason` | 같은 포기의 첫 세션과의 ΔE2000과 잎 수 차이. 같은 조건으로 막고, 안 되면 빈칸과 이유(`is_first_session` 포함) |
| `g_norm_med`, `exg_med`, `cleanup_change_large` | 남은 잎들의 g, ExG 중앙값; 정리로 면적이 크게 바뀐 잎 수 |

`dE_prev_uncorrected` 는 보정하지 않은 색의 차이입니다. 폰의 화이트밸런스와 조명만 바뀌어도 움직입니다.

## 그 밖의 Step 3 파일

```
runs/<run_id>/CONTRACT.md      실행 전에 적는 값들
runs/<run_id>/report.json      필터별 개수, 단계별 통계(by_stage)
data/features/h2_check.json    토마토 소엽 확인의 비율과 게이트 결과 (h2_check)
models/registry.json           모델 등록부. 지금은 h2_tomato 하나(unscored)
```

## `data/roboflow/canopy_boxes.json` (찾아낸 canopy 상자)

`phone_analysis.locate_crops` 가 씁니다. Roboflow `canopy seg` 의 포기 조각을 원본 사진에서 찾아낸 위치입니다.

```json
{"photos": {"img_7112": [{"box": [x1, y1, x2, y2], "polygon": [[x, y], …], "match_score": 0.99, "inliers": 84,
                          "roboflow_class": "canopy-seg", "crop_file": "train/IMG_7112_jpg.rf.….jpg",
                          "export_id": "canopy-seg_v1", "export_version": "1", "work_px": 1600}]}}
```

- 좌표는 원본 사진의 픽셀(EXIF 방향 적용 뒤)입니다.
- 사람이 그린 윤곽이지만 **위치는 이미지 대조로 추정한 것**이라 제안으로 취급합니다. `propose` 가 박스 없는 사진의 제안에 canopy 객체(`origin: roboflow_canopy_seg_located`)로 넣습니다.

## Kaggle 묶음 `runs/<pack_id>/` (SAM 자동 마스크)

`phone_analysis.kaggle_sam_auto` 가 만듭니다. 올리고 실행하는 것은 소유자입니다.

```
dataset/manifest.json, images/<stem>.jpg, code/masks.py, dataset-metadata.json
kernel/sam_auto_kernel.py, kernel-metadata.json
README_KO.md, pack.json
output/masks/<stem>.json, output/run_info.json     Kaggle 실행 뒤 내려받은 것
```

라벨 페이지에 저장된 캐노피 상자가 있는 사진은 상자마다 잘라 낸 조각(`images/<stem>__<canopy id>.jpg`, 결과는 `output/masks/<stem>__<canopy id>.json`)으로 들어갑니다. 없는 사진은 사진 전체가 들어갑니다. `manifest.json` 의 각 항목에 `canopy_id`, `crop_box`, `offset` 이 있습니다.

`output/masks/<stem>.json` 의 다각형은 **원본 사진의 픽셀 좌표**입니다. `propose --masks-from` 이 원본 파일의 sha256이 같은지 확인한 뒤 제안으로 바꿉니다.

## 식물 마스크와 보이는 상태 (C37, S1)

| 파일 | 내용 |
|---|---|
| `data/proposals/plant_mask_leafunion_v1/<crop_id>.json` | 제안(`auto_proposal`). `parts` = 그 canopy에 속한 v2 잎 마스크(`leaf_id`, `polygons`, 원본 사진 픽셀), `crop`, `parts_sha256` |
| `runs/261126_plant_state/sample_random.json` | 무작위 64개와 층별 개수, 규칙 |
| `data/labels/plant_mask/human/<crop_id>.json` | 소유자 답. `verdict` = `ok` / `edited` / `rejected`, `removed_parts`(끈 잎), `merged_parts`(합친 다른 잎 마스크: `leaf_id` + 다각형, **조각 픽셀**. 없으면 빈 목록), `added`·`subtracted`(다각형, **조각 픽셀**), `proposal_sha256`, `sample` = `random` / `picked_by_owner` |
| `data/labels/plant_state/human/<crop_id>.json` | 소유자 답. `states` = `brown_dry` `yellow` `pale` `dark_spots` `leaf_curl` `none` `unknown` 중 고른 것, `worst_spot`(조각 픽셀 또는 null), `sample` |

답에는 픽셀 마스크가 없고 고친 내용만 있습니다. 승인 마스크는 `plant_mask.resolve(answer, proposal)` 이 제안과 답으로 다시 만듭니다. 같은 포기의 답이 여럿이면 `saved_at` 이 늦은 것이 이기고, `cleared: true` 는 답을 지운 표시입니다(`plant_mask.read_answers`).

## 종료 코드

homefarm.A `calib/common.py` 의 규칙을 그대로 옮겼습니다.

| 코드 | 뜻 | 이 단계에서 |
|---|---|---|
| 0 | 정상 | |
| 1 | 게이트 또는 단계 실패 | 목록에 있는 사진이 없거나 열리지 않음 (`photos_meta.json` 은 씀) |
| 2 | 연결 불가 | 쓰지 않음 |
| 3 | 원격에 없음 | 쓰지 않음 |
| 4 | 설정·세션·`photos.csv`·명령줄 오류 | 필수 칸 빠짐, 그룹 충돌 (아무것도 쓰지 않음) |

## 한계

- 스케일이 없습니다. 면적은 픽셀입니다.
- 색은 보정하지 않은 값입니다.
| `data/features/plant_state.csv` | S2 색 값. 승인 식물 마스크 하나에 한 행(버림 제외). `mask_source`, `colour_level = uncorrected`, `params_sha256`, 기준색 `ref_*`, ΔL·Δa·Δb·ΔE 백분위와 IQR, `hist_da`·`hist_db`, k마다 `offcolour_share_k*`·`toward_{yellow,brown,pale,dark,none}_k*`·`edge_share_k*`·`inside_share_k*`·`comp_*_k*`·`leafbox_{max,med}_k*`, `pattern_share`, `cropq_*`, `change_reason`. 소유자 답(상태)은 넣지 않는다. 이미 쓴 행은 바뀌지 않고 새 포기만 더해진다 |
| `runs/261126_plant_state/CONTRACT_S2.md` | S2 파라미터 선언(계산 전에 씀) |
| `runs/261126_plant_state/check_images/<crop_id>{,_photo,_pattern}.jpg` | 확인 그림: 벗어난 색(k = 10) / 사진 + 마스크 선 / 무늬로 나눈 픽셀 |
| `runs/261126_plant_state/random_sample_check.json` | 무작위 표본의 마스크 대조(IoU, 답 비율)와 상태 빈도 |
| `runs/261126_plant_state/S2_report.html` | 값과 사진을 같이 보는 페이지(`python -m phone_analysis.plant_state_report`로 다시 만듦, 저장하는 것 없음) |
| `data/features/plant_state_leafunit.csv` | S2 색 값, **잎마다 재고 포기로 합친 것**. 포기 하나에 한 행. `plant_state.csv`와 같은 열에서 `leafbox_*`가 빠지고 `leaf_n`·`leaf_measured_n`·`leaf_two_tone_n`·`leaf_{max,med}_k*`(잎별 비율)·`leafref_dE_{max,med}`·`leafref_px_share_k*`(잎 사이 차이)가 들어간다. `ref_*`는 잎 기준색들의 중앙값 |
| `data/features/plant_state_leaves.csv` | 위의 잎별 행(`crop_id` + `leaf_id`). `leaf_source` = `own` / `merged` / `drawn`, `measured`, `reason`, 그 잎의 기준색·무늬·k별 비율, `ref_dE_to_plant` |
| `runs/261126_plant_state/CONTRACT_S2_LEAF.md`, `check_images_leaf/`, `S2_report_leaf.html` | 잎 단위의 선언, 확인 그림, 보는 페이지(`python -m phone_analysis.plant_state_report leaf`) |
| `runs/261126_plant_state/S2_leaf_charts.ipynb` | 잎 단위 값의 그래프(VS Code 노트북 뷰어용, 그림이 저장되어 있어 커널 없이 보임). 보는 것일 뿐 데이터가 아님. `python -m phone_analysis.plant_state_notebook`으로 다시 만든다 |
| `data/features/plant_state_extra.csv` | 무늬 나누기 없는 색 값과 모양 값, 포기 62행. `med_<R,G,B,r,g,b,exg,gli,vari,hue_deg,sat,val,L,a,b_lab,chroma>`(잎 픽셀을 합친 중앙값), `std_*`, `spread_*`(잎 중앙값의 최대−최소), `leaf_*_n`, `area_largest_share`, `area_ratio_min_max`, `solidity_{med,min}`, `circularity_med`, `aspect_{med,max}`, `fragments_max`, `plant_solidity` |
| `data/features/plant_state_leaves_extra.csv` | 위의 잎별 행(`crop_id` + `leaf_id`): `med_*`, `std_*`, `shape_area_px`, `solidity`, `circularity`, `aspect`, `fragments`, `touches_crop_border`, `colour_measured`, `shape_measured` |
| `runs/261126_plant_state/CONTRACT_S2_EXTRA.md`, `RANDOM64_S2_EXTRA.md` | 위의 선언과 결과 요약 (`python -m phone_analysis.plant_state_extra`) |
| `runs/261126_plant_state/S2_leaf_values.db` | 잎 단위 값을 Optuna 스터디로 만든 것(VS Code Optuna Dashboard 확장용). 시행 1개 = 포기 1개(62), 파라미터 = 측정값 29개 + `owner_state`·`group`, 값 = k10 벗어난 색 비율. 보는 것일 뿐 데이터가 아님. `python -m phone_analysis.plant_state_optuna`로 다시 만든다 |

## 이미지의 세 갈래와 좌표 (C38, 2026-11-28)

| 갈래 | 파일 | 무엇 | `colour_level` |
|---|---|---|---|
| 측정 (기존) | `<work>/<session>/srgb/<photo>.png` | EXIF 방향 + 색 프로파일 → sRGB. 그 밖의 변화 없음 | `uncorrected` |
| 모델 사본 (기존) | 파일 없음, `segcopy.make` 가 메모리에서 만듦 | 크기 줄임, CLAHE·중앙값 필터(선택). 모델이 보는 것. 숫자를 읽지 않는다 | 해당 없음 |
| 보정 (새로) | `<work>/<session>/corrected/<photo>.png` + `<photo>.correction.json` | 화이트밸런스 + 노출. 전체에 같은 게인, 되돌릴 수 있음. 사진 자체에서 **추정**한 것 | `corrected_reference_free_v1` |

- `<work>` 는 `config.json` 의 `paths.correction_work_root` (기본 `C:/homefarm_data/homefarm_c_work`, OneDrive 밖). 두 PNG 모두 원본에서 다시 만들 수 있는 작업 파일이고 기준값이 아니다. 기존 `paths.work_root`(`data/work`)는 Step 3 `features` 도구가 쓰던 자리로 그대로 둔다.
- 세션: `data/phone/<session>/` 의 세션, 또는 가짜 세션 `manifest`(`correction.manifest_session`). `manifest` 의 `photo_id` 는 `data/sorted/manifest.csv` 의 `file_id`(`ph0001` …)이고 파일 이름은 `<file_id>.png`.
- 보정 이미지는 sRGB 작업 이미지와 **같은 픽셀 격자**다(크기 변경·자르기 없음). 마스크, 상자, 나중의 키포인트·깊이가 같은 좌표를 쓴다.
- **좌표 규약**: 파일에 적는 좌표는 방향을 적용한 이미지의 **x, y 픽셀**(x 오른쪽, y 아래, 원점 왼쪽 위). 행/열(row, column)은 배열 코드 안에서만 쓰고 파일에는 섞지 않는다.
- **이미지 소스 고르기**: 도구는 `correct.load(session, photo, source="srgb" | "corrected")` 한 곳에서 이미지를 받는다. 돌려받은 `colour_level` 을 모든 출력 줄에 적는다. `corrected` 는 요청했을 때만 읽고(도구 옵션 `--image-source corrected`), 보정 파일이 없으면 오류다. 조용히 다른 소스로 넘어가지 않는다. 기존 표와 런은 모두 `uncorrected` 를 읽는다.
- 보정 색을 "참값"이나 "교정된 색"이라고 부르지 않는다. 기준물(마커, 컬러체커, 보드)을 쓰지 않은 추정이다.

### `<photo>.correction.json` (`schema: photo-correction-1`)

| 키 | 뜻 |
|---|---|
| `session_id`, `photo_id`, `run_id`, `tool_version`, `colour_level` | 무엇을 어느 런에서 |
| `params`, `params_sha256` | 쓴 파라미터(`white_balance`, `pixels`, `exposure`)와 그 해시(도구 버전·canopy 출처 포함) |
| `estimator` | `none` / `grey_world` / `shades_of_grey` / `background_grey_world` / `background_shades_of_grey` |
| `pixel_set`, `pixel_count`, `pixel_share` | 조명 추정에 쓴 픽셀: `background`(canopy 상자 밖) 또는 `whole_image` |
| `illuminant_linear_rgb` | 추정한 조명(선형 RGB 평균). `none` 이면 null |
| `wb_gains` | 채널 게인 [R, G, B]. 노출 단계 전에 **G = 1 로 정규화** |
| `exposure_method`, `exposure_pixel_set`, `exposure_pixel_count`, `luminance_median_before`, `exposure_gain` | 노출: 화이트밸런스 뒤 전체 이미지 유효 픽셀의 선형 휘도 중앙값과 실제 적용한 스칼라 게인 |
| `total_gains` | 실제 적용한 채널별 게인 = `wb_gains` × `exposure_gain` |
| `flags` | `fallback_whole_image`, `background_too_small`, `wb_gain_limited`, `exposure_gain_limited`, `exposure_reduced_to_avoid_clipping`, `clipping_share_exceeded`, `no_valid_pixel` |
| `clipped_high_share_before`, `clipped_high_share_after`, `new_clipped_share` | 한 채널이라도 255인 픽셀의 비율(전, 후)과 보정으로 새로 생긴 비율 |
| `inverse` | 되돌리는 변환: 선형 RGB에서 채널별 `gains_linear_rgb` 를 곱하고 sRGB 곡선. 클리핑이 없던 픽셀은 8비트 반올림(±1) 안에서 복원 |
| `source_srgb_png`, `srgb_sha256`, `raw_sha256`, `corrected_png`, `width`, `height`, `coordinates` | 출처 파일과 해시, 크기, 좌표 규약 |

### `data/features/photo_correction.csv`

보정 파일을 만든 사진마다 한 줄(같은 세션·사진·`params_sha256` 은 다시 쓰지 않음). 열: `session_id`, `photo_id`, `colour_level`, `run_id`, `estimator`, `pixel_set`, `pixel_count`, `pixel_share`, `illuminant_{r,g,b}`, `wb_gain_{r,g,b}`, `exposure_method`, `luminance_median_before`, `exposure_pixel_count`, `exposure_gain`, `total_gain_{r,g,b}`, `flags`(`;` 로 이음), `clipped_high_share_before`, `clipped_high_share_after`, `new_clipped_share`, `width`, `height`, `srgb_sha256`, `raw_sha256`, `params_sha256`, `tool_version`, `corrected_png`.

### `runs/261128_correction_rf_v1/`

| 파일 | 내용 |
|---|---|
| `CONTRACT.md` | 파라미터, 계획(세션·장수), 검증 선언. 이미지를 보정하기 전에 씀 |
| `photos_k1.json` | K1에서 파일로 만든 52장의 `photo_id` |
| `k0/k0_pass.csv` | K0 조사(859장의 밝기·조명 추정, 읽기 전용 통과) |
| `validation/survey.csv`, `survey_summary.json` | 859장 × 추정기 5개의 게인과 플래그(이미지를 쓰지 않음) |
| `validation/synthetic.csv`, `synthetic_summary.json` | 합성 색 캐스트·노출 검증 |
| `validation/board.csv`, `board_summary.json` | 보드 흰 칸 채점(채점에만 씀, 보정 파일 없음) |
| `validation/plant_state_compare_{features,features_leaf}.csv`, `plant_state_compare_summary.json` | plant-state 상대 특징을 두 소스에서 계산한 비교 |
| `validation/check_sheet.jpg`, `largest_gains.json` | 게인이 큰 10장의 전후 확인 시트와 게인 순 목록 |
| `RESULTS.md` | 결과 요약 |

v2 런 `runs/261129_correction_rf_v2/` 는 같은 형식이다. 다른 점: 보정 파일 폴더 `<work>/manifest/corrected_rf_v2/`(`correction.corrected_dir`), 추가 출력 `validation/check_sheet_compare.jpg`(v1 시트의 같은 10장: 보정 없음 / v1 / v2), `validation/background_vs_whole.csv` + `_summary.json`(관엽 52장, 배경 추정과 전체 추정의 게인 차이). v1의 `correction` 설정은 `runs/261128_correction_rf_v1/config_block_v1.json`.

### 다음 작업(기관·골격·깊이)이 지킬 것

- **기본 이미지 소스는 `uncorrected`**(소유자, C38 K1 답 3). 보정본은 비교용으로만 읽는다.

- 색은 선언한 소스(`srgb` 또는 `corrected`)에서 읽고 `colour_level` 을 줄마다 적는다.
- 깊이 백엔드의 입력 이미지 소스는 **설정으로 고를 수 있게** 하고(sRGB 원본 / 보정), 둘을 비교한다. 보정이 사전학습 깊이 모델에 도움이 된다고 가정하지 않는다.
- 키포인트·부착점·깊이 맵은 위 좌표 규약(x, y 픽셀, 같은 격자)을 쓴다.

## 기관·골격 (C39, G1)

좌표: 모든 출력은 방향을 적용한 원본 사진의 **x, y 픽셀**(x 오른쪽, y 아래)이다. 답과 제안은 항목(조각) 픽셀로 저장하고 `crop` 을 함께 둔다: 사진 x = `crop[0]` + x, 사진 y = `crop[1]` + y (배율 1).

| 파일 | 내용 |
|---|---|
| `config/organs.json` | G1 값: 이미지 소스, 출처, 스키마, 표본 규칙(장면 묶음 26), 페이지, SAM 선 프롬프트, 골격·가지치기, 잎몸 후보 |
| `runs/261129_organ_g0/` | G0: `photo_views.csv`(317장 시점·잎자루 판정, `owner_check` 칸), 확인 시트, `organ_schema_proposal.json`, `CAPTURE_GUIDE_petiole.md`, `depth_timing_pc.json`, `G0_REPORT.md` |
| `runs/261129_organ_g1/CONTRACT.md` | G1 선언(아무것도 만들기 전에 씀, `params_sha256`) |
| `runs/261129_organ_g1/sample_g1.json` | 항목 31개: `item_id`(canopy면 `crop_id`, 사진 전체면 `<photo>_whole`), `photo_id`, `canopy_id`, `kind`, `scene_group`, `scene_photos`, `crop` |
| `C:/homefarm_data/homefarm_c_work/organ_page/` | 라벨 페이지(`index.html`, `data.js`, `proposals.js`, `images/`). OneDrive 밖, `python -m phone_analysis.organs page` 로 다시 만든다. 데이터 아님 |
| `data/labels/alocasia_organs/human/<item_id>.json` | 소유자 답(`schema: alocasia-organs-human-1`, 아래) |
| `data/proposals/alocasia_organs_sam_v1/<item_id>/<axial_id>_<key8>.json` | SAM 선 프롬프트 제안(`organ-sam-proposal-1`): `line_key`, `polygons`(항목 픽셀), `sam_score`, `prompt`, `model`, `sha256`. 선 버전마다 새 파일 |
| `runs/261129_organ_g1/graphs/<item_id>/<answer_sha12>.json` | 골격 그래프(`organ-graph-1`, 아래). 답의 해시가 같으면 다시 만들지 않는다 |

### 소유자 답 `alocasia-organs-human-1`

| 키 | 뜻 |
|---|---|
| `item_id`, `photo_id`, `canopy_id`, `crop`, `coordinates`, `saved_at`, `cleared` | 무엇을, 언제. 같은 항목은 나중 `saved_at` 이 이기고 `cleared` 는 지운다 |
| `status` | `labelled` / `no_petiole_visible` |
| `axial[]` | `axial_id`(`a1`…), `organ`(`petiole` / `axial_unknown`), `points`(밑동 쪽 → 잎 쪽, 항목 px, 정수), `width_px`(정수), `blade_leaf_id`(소유자가 이은 잎, 없으면 null), `proposal`({`name`, `file`, `sha256`, `verdict`: `accepted` / `rejected`} 또는 null) |
| `plant_base` | {`xy`, `visibility`: `visible` / `hidden_by_pot_or_soil`} 또는 null |
| `blade_points[]` | {`kind`: `blade_base` / `blade_tip`, `xy`, `leaf_id`(잎 마스크 안에 찍었을 때)} |
| `exclude[]` | 철망·지지대 다각형(항목 px). 이 안의 골격은 잎자루 후보가 아니다 |
| `axial[].group_id`, `group_order`, `whole_visible` | (선택, 2026-11-29 추가) 같은 잎자루의 보이는 조각 묶음(`g1`…, 밑동 쪽부터 1, 2…), 밑동부터 잎몸까지 하나도 안 가린 선이면 true |

### 골격 그래프 `organ-graph-1`

| 키 | 뜻 |
|---|---|
| `axial[]` | 축 하나마다: `provenance`(`human_line` 또는 `proposal:alocasia_organs_sam_v1 (owner accepted)`), `drawn_line_photo`, `drawn_width_px`, `owner_blade_link`, `mask_area_px`, `skeleton_raw`, `skeleton_pruned`, `pruning[]`, `excluded_skeleton_px`, `flags` |
| `skeleton_*` | `endpoints[]`({`node`: `e<i>`, `xy`}), `junction_regions[]`(이웃 갈림 픽셀을 하나로, {`node`: `j<i>`, `xy` 중심, `pixels`}), `paths[]`({`path_id`, `src`, `dst`, `coords` 순서 있는 [x, y], `length_px`, `width_px` {med, min, max} = 화면상 너비, `direction_deg` {start, end} = atan2(dy, dx), `kind`}) |
| `pruning[]` | 끝 가지마다 `length_px`, `junction_radius_px`, `protrusion_px`, `keypoint_support`, `pruned` |
| `blades[]` | 잎 마스크 제안마다 `base`, `tip`: {`xy`, `provenance`: `human` / `geometric_candidate`, `rule`, `flags`(`on_crop_border`)} |
| `plant_base` | 소유자 점(사진 px), `provenance: human` |

길이·너비는 **화면상 픽셀**이고 실제 크기가 아니다. 갈림은 화면 위상의 관찰이지 해부학적 가지가 아니다. 학습된 축 기관 모델은 아직 없다(G4).

### 가려진 잎자루 채점 `runs/261129_organ_occlusion_v1/`

| 파일 | 내용 |
|---|---|
| `CONTRACT.md` | `config/organs.json` `occlusion` 값(사례를 만들기 전에 씀) |
| `cases_<key8>.json` | `whole_visible` 잎자루에서 만든 사례: `before`, `hidden_truth`, `after`(사진 px, 1 px 간격), `gap_centre_share`, `gap_length_share`, `width_px` |
| `scores_<key8>.json` | 방법마다 사례마다 `mean_px`, `max_px`, `mean_over_width`, `within_half_width_share`, `length_ratio`, `status: inferred`, 그리고 틈 길이별 중앙값 |

`python -m phone_analysis.occlusion cases` → `score`. 모든 값은 화면상 픽셀이다.

## 깊이 (C39, G2) `runs/261129_organ_depth_v1/`

깊이 모델: Depth Anything V2 Small(`depth-anything/Depth-Anything-V2-Small-hf`, revision `5426e4f0…`, Apache-2.0). 설정은 `config/organs.json` `depth`, 코드는 `phone_analysis/organ_depth.py`와 `phone_analysis/providers/depth.py`. 모든 값은 `proposal:depth_anything_v2_small@<rev12>`, `model_estimate_unvalidated` 이다.

- 값은 **상대 역깊이**이다. 클수록 가깝다.
- 단위가 없고 사진끼리 비교할 수 없다. 미터가 아니다.
- x, y, 깊이를 합쳐도 3차원 좌표가 아니다.

| 파일 | 내용 |
|---|---|
| `CONTRACT.md` | 추론 전에 쓴 `depth` 값과 params_sha256 |
| `inference/<photo>.json` | 사진 한 장의 기록: 입력 경로와 sha256, 사진 크기, 모델·revision·torch·transformers 버전, 스레드 수, 원래 크기 지도(`native`)의 경로·sha256·크기·추론 시간, 사진 좌표로 돌리는 식, 좌우 뒤집기 일치도(`consistency_horizontal_flip`), 보정본이 있으면 보정본과의 일치도(`corrected.agreement_with_srgb`) |
| `samples_<key8>.json` | 소유자 선마다 `centreline`과 `band_region`. `centreline`에는 점 수, 쓴 점 수, 쓴 깊이 칸 수, 뺀 점(`left_out`: 잎 마스크, 다른 잎자루 띠, 뺄 영역), 중앙값·사분위·MAD, 밑동→잎 세 구간 프로필, `photo_percentile_of_median`(사진 안 백분위)이 들어 있다. `band_region`은 선 띠 안의 깊이 칸 통계이다. 잎 마스크마다(`leaves`) 같은 통계도 있다 |
| `depth_sheet_NN.jpg` | 사진과 깊이 미리보기를 나란히 놓은 묶음. 눈으로 보는 용도이고, 사진마다 색 범위가 다르다 |

깊이 지도는 OneDrive 밖에 둔다(`C:/homefarm_data/homefarm_c_work/organ_depth_v1/`).

- `native/<photo>__srgb.npy`: float32, 모델 입력 크기.
- `native/<photo>__srgb_hflip.npy`: 좌우를 뒤집은 사진의 출력. 뒤집힌 채로 저장한다.
- `native/<photo>__corrected.npy`: 보정본이 있는 사진만.
- `previews/<photo>.png`: 미리보기.

사진 좌표로 바꾸는 식: `x = (u + 0.5) * W / w - 0.5`, `y = (v + 0.5) * H / h - 0.5`. 14의 배수로 맞추느라 가로세로 비가 조금 달라지므로 축마다 배율을 따로 쓴다.

`python -m phone_analysis.organ_depth run` → `sample` → `sheet`.

## 연결·앞뒤·기울기 (C39, G3) `runs/261129_organ_g3/`

코드는 `phone_analysis/organ_attach.py` 이고, 설정은 `config/organs.json` `attach` 에 있다. 기준은 소유자가 그은 선이다(2026-11-29 소유자 결정).

| 파일 | 내용 |
|---|---|
| `CONTRACT.md` | `attach` 값(계산 전에 씀) |
| `items/<item>/<input_sha12>.json` | 항목 하나의 결과(`alocasia-organs-g3-1`). 입력 해시는 소유자 답, 깊이 sha256, 잎 마스크, 설정으로 만든다. 입력이 같으면 다시 계산하지 않는다 |

**항목 파일의 칸**

**`records[]`** (선마다):
- `node_id`, `organ`, `provenance`
- `visible_geometry`: 사진 좌표 중심선, 너비 px
- `parent_candidates.base_end` 와 `parent_candidates.blade_end`:
  - `status`: `visible_evidence` / `inferred` / `unresolved`
  - `outcome`: `candidate` / `owner_link` / `competing_candidates` / `no_supported_attachment` / `no_plant_base_point`
  - `candidates[]`: 대상, 틈 px, 근거 성분(`distance`, `tangent`, `keypoint`, `depth_diff_over_spread`, `depth_weight` 0), `evidence_score`(휴리스틱, 확률 아님), `hypothesis_path`
- `local_depth`
- `lean`: 밑동·가운데·끝의 화면 세로 기준 각도, 굽음, 길이, 너비, 처짐(sag). 모두 화면상, 한 시점, 카메라 기울기 모름

**나머지 칸:**
- `continuations[]`: 조각 A의 잎 쪽 끝에서 조각 B의 밑동 쪽 끝으로 이어지는 가려진 구간 가설. hermite 경로, `inferred`.
- `front_back[]`: 마스크가 겹친 쌍(잎·잎자루·잎). 겹친 곳과 각 기관 둘레의 깊이 중앙값, `values`(차이/퍼짐, 깊이로 더 가까운 쪽, 겹친 곳 깊이가 더 가까운 쪽), `status: unresolved`. 앞뒤 기록은 연결 기록과 따로 둔다.
- `plant`: 잎자루 밑동 각도의 범위, 밑동에서 잎 중심까지의 거리를 식물 크기로 나눈 값.
- `instance_map`: OneDrive 밖의 uint16 PNG(잘라낸 이미지 좌표). 0은 없음, 잎은 1부터, 소유자 선 띠는 1001부터이며 잎 위에 그린다. `ids` 표가 있다.
- `sources`, `transform`, `g1_blade_candidates`, `g1_endpoints`, `not_available`(확률 지도 위 최소비용 경로, G4).

### 소유자 확인 답 `data/labels/alocasia_organs_check/human/<item>.json` (`alocasia-organs-check-1`)

`item_id`, `input_sha256`(답한 계산 결과), `saved_at` 과 아래 세 칸이 있다.
- `blade_end`: `{node_id: leaf_id | "none" | "cant_tell" | {"click_xy": [x, y]}}`. `click_xy` 는 잎 마스크가 없는 사진 전체 항목에서 소유자가 누른 잎의 위치이다(사진 px)
- `front_back`: `{pair_id: 앞에 있는 기관 id | "cant_tell"}`
- `continuation`: `{"a1>a2": "yes" | "no" | "cant_tell"}`

`python -m phone_analysis.organ_attach run` → `page` → (소유자 답) → `score`.

## 잎자루 모델 학습 자료 (C39, G4) `runs/261130_organ_g4/`

| 파일 | 내용 |
|---|---|
| `CONTRACT.md` | `config/organs.json` `g4` 값(무엇이든 만들기 전에 씀) |
| `dataset_manifest.json` = 데이터셋의 `labels.json` (`homefarm-c-organ-g4-labels-1`) | 사진마다 `file_id`, 원본 데이터셋, 파일 이름, sha256, 원본·작업 크기, 배율, `items`, `no_petiole_items`, `valid_regions_work_xyxy`, `lines[]`(`points_work`, `width_work` 와 원본 좌표 `points_photo`, `width_photo`), `exclude_work`, `n_lines`, `fold`. 학습·채점 값도 함께 적혀 있다 |
| `folds.json` | 묶음별 사진과 선 수 |
| `HOW_TO_RUN.md` | 소유자용 실행 안내 |
| `results/` | 학습 뒤 `organ_g4 collect` 로 복사한 숫자: `run_info.json`(입력 sha256, 버전, GPU), `summary.json`, `fold_<k>/<loss>/metrics.json`, `train_log.csv` |

데이터셋과 커널 폴더, 가중치는 OneDrive 밖(`C:/homefarm_data/homefarm_c_work/organ_g4/`)에 둔다. 좌표는 작업 사진 픽셀이고, 작업 좌표 = 원본 좌표 × 배율이다.

## 잎자루 모델 2차: 모델 선 제안과 소유자 채점 (C39, G4 2차) `runs/261130_organ_g4r2/`

| 파일 | 내용 |
|---|---|
| `CONTRACT.md` | `config/organs.json` `g4r2` 값과 g4 학습 설정(사진을 고르기 전에 씀) |
| `sample_r2.json` | 고른 사진 20장(`file_id`, 파일, sha256, 작업 크기, 배율), 후보 수, 항목(G1 규칙: 포기 조각마다 하나, `round = g4r2`, 장면 번호는 G1 다음부터) |
| `results/` | 커널 출력의 숫자: `run_info.json`(입력 sha256, 버전, `plan`), `train_log.csv`, `predict.json`(사진마다 확률 그림 sha256, 0.5 이상 비율) |
| `proposals_summary.json` | 사진마다 뽑은 선 수, 항목별 선 수, 항목 밖이라 버린 선 수 |

- 제안: `data/proposals/organ_axial_g4r2_v1/<item_id>.json` (`organ-axial-model-proposal-1`). `lines[]` 마다 `model_id`(m1, m2, …), `points`(항목 픽셀, 첫 점 = 아래쪽 끝), `width_px`, `mean_prob`, `length_photo_px`, `sha256`(= sha256 of JSON `[points, width_px]`). `prob_png_sha256` 은 커널 확률 그림의 해시이다.
- 확률 그림(작업 해상도 uint8 PNG)과 가중치 `final.pt` 는 OneDrive 밖 `C:/homefarm_data/homefarm_c_work/organ_g4r2/output/` 에 둔다.
- 소유자 답은 G1과 같은 `data/labels/alocasia_organs/human/<item_id>.json` 이다. 더해진 키:
  - `axial[].model` = `{name, id, sha256, verdict: "accepted"}`: 받은 모델 선. 버린 선은 `axial` 에 없다.
  - `model_review` = `{proposal_name, verdicts: {model_id: accepted | rejected}, owner_drawn}`. 지운 선과 "잎자루 안 보임"으로 저장한 항목의 선은 `rejected` 이다.
- `organ_g4r2 score`: 받은 수, 버린 수, 소유자가 새로 그린 수를 항목별·합계로 센다.
