# 라벨 작업 안내 (Step 2)

모델이 낸 **제안**을 페이지에서 보고, 사람이 **답**을 저장합니다.
제안은 결과가 아닙니다. 제안 파일(`proposals/`)과 사람의 답(`human/`)은 서로 다른 폴더에 있고, `human/` 에는 페이지의 저장만 씁니다.

## 순서

```
① 제안 만들기      python -m phone_analysis.propose    --config config/config.json --task <task> --source <세션 또는 export>
② 페이지 만들기    python -m phone_analysis.label_page --config config/config.json --task <task>
③ 페이지 열기      data/labels/<task>/page/index.html  (Chrome 또는 Edge)
④ 폴더 연결        페이지 위쪽 "① human 폴더 연결" → data/labels/<task>/human 선택 (한 번만)
⑤ 라벨, 저장       사진마다 "이 사진 완료 → 다음" (Enter)
⑥ 내보내기         python -m phone_analysis.export_labels --config config/config.json --task <task>
⑦ 겹(fold) 제안 갱신 python -m phone_analysis.split --config config/config.json
```

- `--source` 는 폰 세션 ID(`data/phone/<session_id>`)나 Roboflow export 폴더 이름(`data/roboflow/<export_id>`)입니다.
- ①은 이미 있는 제안을 건너뜁니다. 다시 만들려면 `--force`.
- SAM과 H2는 이 PC의 별도 파이썬 환경에서 돕니다(README "이 PC에서 SAM 돌리기"). 모델 없이 페이지만 먼저 보려면 `--provider demo` (가짜 제안).
- SAM 자동 마스크는 사진당 약 5분이 걸려 **Kaggle에서 돌립니다**(결정 C15). `kaggle_sam_auto` 로 묶음을 만들고, 실행 결과를 `propose --masks-from <묶음>/output` 으로 들여옵니다. 순서는 README "예전 알로카시아 사진 넣기"에 있습니다.
- Roboflow 알로카시아 박스 데이터셋은 내려받을 수 없어서(`docs/roboflow_exports.md`) 박스 프롬프트 경로는 지금 쓰지 않습니다.

## 세 가지 작업

| task | 제안 | 사람이 하는 일 |
|---|---|---|
| `tomato_boxes` | 처음엔 없음 (학습한 검출기가 생기면 그 출력) | **화방 박스**와 **캐노피 박스**를 그립니다. 캐노피는 포기 하나 전체를 감싸는 박스이고, 사진에 보이는 모든 포기에 그립니다(결정 C27). 화방은 꽃·봉오리가 있는 것만 그립니다. 화방이 안 보이면 "화방 안 보임"을 체크합니다. 규칙 전체는 `docs/truss_labelling_rules.md`. |
| `tomato_leaf_check` | H2 소엽 마스크 | 마스크마다 **온전한 소엽 / 붙음 / 조각 / 잎 아님**. |
| `foliage_leaf_mask` | Roboflow 잎 박스 → SAM 마스크. 박스 없는 사진(새 폰 사진)은 SAM 자동 마스크 | 마스크마다 **수락 / 거부 / 합치기 / 나누기 / 다시 그리기**. **마스크는 무늬 부분까지 포함해야 합니다.** 캐노피 박스를 고치고, 잎 단계(새순/성엽/노엽)를 확인합니다. |

**라벨 범위(결정 C20): 사진에 보이는 모든 잎을 라벨하고, 포기마다 canopy 상자를 하나씩 그립니다.** 가운데 포기만 하지 않습니다. 예전 사진 일부에는 Roboflow `canopy seg` 에서 찾아낸 canopy 상자가 제안으로 들어 있습니다. 위치가 맞는지 보고, 틀리면 옮기거나 지우고, 빠진 포기는 새로 그립니다.

`tomato_boxes` 를 먼저 하세요. `tomato_leaf_check` 제안은 거기서 저장한 캐노피 박스를 읽어 가운데 포기를 가립니다.

## 그룹 지정 (알로카시아)

- **모든 알로카시아 사진**(폰 사진과 Roboflow 이미지)에서 그룹은 페이지에서 **포기(캐노피)마다** 정합니다(추가 지시 A3). 캐노피 박스를 고르고 무늬종/비무늬종을 지정합니다. 품종 이름은 선택입니다.
- 한 사진의 포기가 모두 같으면 "사진 전체 같은 그룹"을 쓰면 됩니다. `photos.csv` 에 그룹이 적힌 사진은 그 값이 이 칸의 **처음 값**으로 들어와 있습니다. 포기마다 바꿀 수 있습니다.
- 저장되는 값: 캐노피마다 `canopy_group` 과 `group_source` (`owner_canopy` = 그 포기에 직접 지정, `owner_photo_shortcut` = 사진 전체 값).
- 그룹은 학습 모델과 무늬 분리 방식을 **포기마다** 고르는 데 씁니다.
- 그룹이 없는 포기와 그 마스크는 **저장은 되지만 학습 내보내기에서 빠집니다.** 몇 개가 기다리는지 페이지 위쪽과 내보내기 출력(`waiting_for_group`, `canopy_groups` 의 set / waiting)에 나옵니다.

### 폰 사진의 잎 마스크 제안: 캐노피 상자 안에서만 (추가 지시 C2)

폰으로 찍은 알로카시아 사진(`foliage_whole`)은 SAM 자동 마스크를 **캐노피 상자마다 그 안에서만** 만듭니다. 순서:

1. 페이지에서 캐노피 박스를 포기마다 그리고(또는 제안을 고치고) 저장합니다.
2. `kaggle_sam_auto` 로 묶음을 만들면 저장된 캐노피 상자마다 잘라 낸 조각이 들어갑니다. Kaggle 결과를 `propose --masks-from … --force` 로 들여오면 잎 마스크 제안이 캐노피별로 다시 만들어집니다.
3. 페이지를 다시 만들고(`label_page`) 마스크를 판정합니다. 이미 저장한 답은 그대로 남습니다.

저장된 캐노피 상자가 아직 없는 사진은 사진 전체에서 만들고, 제안 파일에 `whole_photo_no_human_canopy` 라고 적힙니다.

## 화면 읽는 법

포기(캐노피)가 둘 이상이면 **캐노피마다 다른 색**으로 그리고 상자 왼쪽 위에 그 캐노피의 id를 적습니다(COMMON §2.1, rev 6). 하나뿐이면 주황색입니다. `proposals/` 의 PNG도 같습니다.

| 표시 | 뜻 |
|---|---|
| 주황 굵은 박스 | 캐노피. `centre_only` 모드에서는 가운데 포기만 주황이고 나머지는 회색. `all_canopies` 모드(지금 기본값)에서는 모든 캐노피가 주황 |
| 초록 / 노랑 / 하늘 | 성엽 / 노엽 / 새순 (단계 없음 = 초록) |
| 분홍 | 화방 |
| **얇고 흐린 회색** | 버린 것 — 가운데 포기가 아니라고 판정 |
| 빨간 점선 | 사람이 제외한 것 (거부, 잎 아님 등) |
| 점선 테두리 | 아직 판정 안 함 |

- 회색은 **제안을 만들 때**의 판정입니다. 캐노피 박스를 고친 뒤 회색을 새로 보려면 ①을 `--force` 로 다시 돌립니다.
- 회색 판정에는 초점 필터도 들어 있습니다(가장 또렷한 잎보다 많이 흐린 잎을 버림). 끄려면 `config.json` 의 `thresholds.centre_plant.leaf_focus_min` 을 0으로 둡니다.
- 캐노피 박스가 없는 사진은 전부 세고 `no_canopy_all_counted` 로 표시됩니다.
- 사진마다 같은 그림이 `proposals/<task>/<사진>.png` 로도 저장됩니다.

조작: 휠 = 확대, 오른쪽 버튼 끌기 = 이동, `F` = 화면 맞춤, `Tab` = 다음 미판정, `S` = 저장, `Enter` = 완료하고 다음. 나머지 단축키는 페이지 오른쪽에 있습니다.

## 내보내기 결과

```
data/labels/<task>/export/<subset>/coco.json
data/labels/<task>/export/<subset>/yolo/labels/<key>.txt, images.txt, classes.txt
data/labels/<task>/export/summary.json
```

- `<subset>`: 토마토는 `all`, 알로카시아는 `variegated` / `non_variegated`.
- **완료 표시한 사진만** 나갑니다. 판정 안 한 마스크는 빠지고 `unjudged` 로 셉니다.
- 이미지는 복사하지 않고 경로만 적습니다.
- 주석마다 가운데-포기 판정(`centre_plant_kept`)이 붙습니다. 사람이 고친 캐노피 박스로 다시 계산한 값이고, 초점 필터는 빼고 계산합니다.

## 한계

- 스케일이 없습니다. 좌표와 면적은 픽셀입니다.
- 색은 보정하지 않은 값입니다.
