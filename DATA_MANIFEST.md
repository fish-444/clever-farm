# 데이터와 모델 목록 (GitHub에 없는 것)

이 저장소에는 **코드만** 있습니다. 아래 파일과 폴더는 일부러 뺐습니다(`.gitignore`, `sync_clever_farm.ps1`).
**보관 장소: 위치 정하는 중** — 지금은 모두 주인의 노트북에만 있습니다(외부 백업 없음).
위치가 정해지면 이 문서의 "어디에" 칸을 채웁니다.

기준일 2026-12-07. 크기는 그날 잰 값입니다.

## 1. 스캔 서버가 실제로 쓰는 가중치 (가장 중요)

`clever-green/homefarm.D/api/scan_engine.py` 는 환경 변수 `CG_MODELS_DIR` 폴더에서 읽습니다
(그 폴더 안 `manifest.json` 이 파일 이름·점수를 적어 둠).

| 파일 (`CG_MODELS_DIR` 기준) | 지금 위치 | 크기 (B) | sha256 | 어디에 |
|---|---|---|---|---|
| `canopy_detector_v14/last.pt` | `C:\homefarm_data\clever_green_models\` | 19,229,722 | `c63633c84f39259ec3317d07c35145417a05a490334a2136ab4eac3e4ede3596` | 정하는 중 |
| `leaf_box_detector_v14/last.pt` | `C:\homefarm_data\clever_green_models\` | 19,286,554 | `14175892f9df0ef246745ba55a9780c82cf3058e1b585a54a51dc45daba66164` | 정하는 중 |
| `manifest.json` | 같은 폴더 | 1,489 | (작은 글 파일) | 정하는 중 |

같은 두 파일이 `homefarm.C/models/*_detector_v14/v0.1_human_v14/final/last.pt` 에도 있습니다(sha256 같음).

## 2. 데이터 폴더

| 저장소 경로 | 이 PC 위치 | 크기 | 파일 수 |
|---|---|---|---|
| `clever-garden/homefarm.A/data/` | `홈팜/homefarm.A/data/` | 0.0 MB | 6 |
| `clever-garden/homefarm.A/models/` | `홈팜/homefarm.A/models/` | 0.0 MB | 1 |
| `clever-garden/homefarm.A/logs/` | `홈팜/homefarm.A/logs/` | 0.0 MB | 1 |
| `clever-garden/homefarm B/runs/` | `홈팜/homefarm B/runs/` | 0.5 MB | 4 |
| `clever-garden/homefarm B/simulink/results/` | `홈팜/homefarm B/simulink/results/` | 37.8 MB | 49 |
| `clever-garden/homefarm B/_backup_2026-11-22_before_hw_sync/` | `홈팜/homefarm B/_backup_2026-11-22_before_hw_sync/` | 0.2 MB | 20 |
| `clever-green/homefarm.C/data/` | `홈팜/homefarm.C/data/` | 4,837.4 MB | 5,898 |
| `clever-green/homefarm.C/runs/` | `홈팜/homefarm.C/runs/` | 1,900.1 MB | 5,316 |
| `clever-green/homefarm.C/models/` | `홈팜/homefarm.C/models/` | 748.0 MB | 60 |
| `clever-green/homefarm.C/model2/runs/` | `홈팜/homefarm.C/model2/runs/` | 109.5 MB | 324 |
| `clever-green/homefarm.C/app_data/` | `홈팜/homefarm.C/app_data/` | 0.9 MB | 5 |
| `clever-green/homefarm.C/_ref/` | `홈팜/homefarm.C/_ref/` | 2.9 MB | 125 |

## 3. 모든 가중치 파일 (학습 결과 포함)

`yolo11s.pt` 는 Ultralytics 공개 COCO 가중치(AGPL-3.0)라 다시 받을 수 있습니다. `sam2.1_hiera_base_plus.pt` 는 Meta 공개 가중치입니다.

| 가중치 파일 (이 PC 위치, `홈팜/` 기준) | 크기 (B) | sha256 |
|---|---|---|
| `homefarm.C/models/sam2.1_hiera_base_plus.pt` | 323,606,802 | `a2345aede8715ab1d5d31b4a509fb160c5a4af1970f199d9054ccfb746c004c5` |
| `homefarm.C/models/canopy_detector_v14/v0.1_human_v14/final/last.pt` | 19,229,722 | `c63633c84f39259ec3317d07c35145417a05a490334a2136ab4eac3e4ede3596` |
| `homefarm.C/models/canopy_detector_v14/v0.1_human_v14/fold_1/best.pt` | 19,230,298 | `9e0172b48fd572da3e1bc98927318eb113d78420f985e4e9e8db7441d52b8d6e` |
| `homefarm.C/models/canopy_detector_v14/v0.1_human_v14/fold_1/last.pt` | 19,230,298 | `8f206a520b500953540abca24ee258e1c39f1890cfacce39119269ed58529ef6` |
| `homefarm.C/models/canopy_detector_v14/v0.1_human_v14/fold_2/best.pt` | 19,230,298 | `43cc7e65474a4d3cedd981c1f60d9a8f3892a1157bb043a3bb85c1511c968256` |
| `homefarm.C/models/canopy_detector_v14/v0.1_human_v14/fold_2/last.pt` | 19,230,298 | `a3e094c13420bba81e56139c00db6e590e12b20f7e15fc13ef6ffa75e929fd1d` |
| `homefarm.C/models/canopy_detector_v14/v0.1_human_v14/fold_3/best.pt` | 19,230,298 | `5770fe8faaba60f56df44c7a0e05210903edaa4f90c5d6f8162c67ba4ea95e87` |
| `homefarm.C/models/canopy_detector_v14/v0.1_human_v14/fold_3/last.pt` | 19,230,298 | `a73c61179f18a154e464591b1eb5dbd3b47fc79ee6e4ec4487f4326a51c493f1` |
| `homefarm.C/models/canopy_detector_v14/v0.1_human_v14/fold_4/best.pt` | 19,230,298 | `97659b7908f8cf7c326f92bfc728b6e635493619d136f11f69e8f9e6aecf3b84` |
| `homefarm.C/models/canopy_detector_v14/v0.1_human_v14/fold_4/last.pt` | 19,230,298 | `fcc6fce70e013640812ba0e45404947e6aa66d01c9cea275119e2445714c9d63` |
| `homefarm.C/models/canopy_detector_v14/v0.1_human_v14/fold_5/best.pt` | 19,230,298 | `dc975cceeb95450093a062472e63def86efa0946783f8732fd7a95cb7da27390` |
| `homefarm.C/models/canopy_detector_v14/v0.1_human_v14/fold_5/last.pt` | 19,230,298 | `982987767c18aaf5fc2930a5597f8cd16d57714038a9015abe11f257fc6c8fea` |
| `homefarm.C/models/leaf_box_detector_v14/v0.1_human_v14/final/last.pt` | 19,286,554 | `14175892f9df0ef246745ba55a9780c82cf3058e1b585a54a51dc45daba66164` |
| `homefarm.C/models/leaf_box_detector_v14/v0.1_human_v14/fold_1/best.pt` | 19,286,554 | `ba36ba7c3ed3503c4b7316a37630aee0f49361b4f613d423e769e6733a8d5b8c` |
| `homefarm.C/models/leaf_box_detector_v14/v0.1_human_v14/fold_1/last.pt` | 19,286,554 | `146cb5c88ed0d659370d5b4224142806f9f118710f1216355413cd5b7da01247` |
| `homefarm.C/models/leaf_box_detector_v14/v0.1_human_v14/fold_2/best.pt` | 19,286,554 | `82f011afdc7d2e61be1eac5b9e5d19d2507ff4c7fd369ba4e7091be8ebeb5b85` |
| `homefarm.C/models/leaf_box_detector_v14/v0.1_human_v14/fold_2/last.pt` | 19,286,554 | `9fcbd50d2dd78ba3a8e75b858af57463a23e51f3ae167d1ba7254fe63e4aa4f7` |
| `homefarm.C/models/leaf_box_detector_v14/v0.1_human_v14/fold_3/best.pt` | 19,286,554 | `ecedd90ac9606ea7b00b7ac794685a038e6a376169ceec84c837108716d94116` |
| `homefarm.C/models/leaf_box_detector_v14/v0.1_human_v14/fold_3/last.pt` | 19,286,554 | `a946cb7051073f78941f4d9041d76cd2f6d5c41a351963cd9e23cc23ab826268` |
| `homefarm.C/models/leaf_box_detector_v14/v0.1_human_v14/fold_4/best.pt` | 19,286,554 | `797951d4b93100a5aa6474aabbefd725a437c79613377ca943f94a8b1fca1f84` |
| `homefarm.C/models/leaf_box_detector_v14/v0.1_human_v14/fold_4/last.pt` | 19,286,554 | `b75d31dae557f9e2f2ddb68f150cbe6357f5db14caf683e9da70a122ba2ef930` |
| `homefarm.C/models/leaf_box_detector_v14/v0.1_human_v14/fold_5/best.pt` | 19,286,554 | `8e887d975a71477f1f6f246aaed7c9170ce74b3bdf6b6959937884bbc527ff94` |
| `homefarm.C/models/leaf_box_detector_v14/v0.1_human_v14/fold_5/last.pt` | 19,286,554 | `bee0aa070630706aa16f75b802afe74ec44f66ee162bbde0b35939c9c3bb3e8a` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/canopy_cv/fold_1/best.pt` | 19,230,298 | `9e0172b48fd572da3e1bc98927318eb113d78420f985e4e9e8db7441d52b8d6e` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/canopy_cv/fold_1/last.pt` | 19,230,298 | `8f206a520b500953540abca24ee258e1c39f1890cfacce39119269ed58529ef6` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/canopy_cv/fold_2/best.pt` | 19,230,298 | `43cc7e65474a4d3cedd981c1f60d9a8f3892a1157bb043a3bb85c1511c968256` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/canopy_cv/fold_2/last.pt` | 19,230,298 | `a3e094c13420bba81e56139c00db6e590e12b20f7e15fc13ef6ffa75e929fd1d` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/canopy_cv/fold_3/best.pt` | 19,230,298 | `5770fe8faaba60f56df44c7a0e05210903edaa4f90c5d6f8162c67ba4ea95e87` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/canopy_cv/fold_3/last.pt` | 19,230,298 | `a73c61179f18a154e464591b1eb5dbd3b47fc79ee6e4ec4487f4326a51c493f1` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/canopy_cv/fold_4/best.pt` | 19,230,298 | `97659b7908f8cf7c326f92bfc728b6e635493619d136f11f69e8f9e6aecf3b84` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/canopy_cv/fold_4/last.pt` | 19,230,298 | `fcc6fce70e013640812ba0e45404947e6aa66d01c9cea275119e2445714c9d63` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/canopy_cv/fold_5/best.pt` | 19,230,298 | `dc975cceeb95450093a062472e63def86efa0946783f8732fd7a95cb7da27390` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/canopy_cv/fold_5/last.pt` | 19,230,298 | `982987767c18aaf5fc2930a5597f8cd16d57714038a9015abe11f257fc6c8fea` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/canopy_final/yolo11s.pt` | 19,313,732 | `85a76fe86dd8afe384648546b56a7a78580c7cb7b404fc595f97969322d502d5` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/canopy_final/final/last.pt` | 19,229,722 | `c63633c84f39259ec3317d07c35145417a05a490334a2136ab4eac3e4ede3596` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/leafbox_cv/fold_1/best.pt` | 19,286,554 | `ba36ba7c3ed3503c4b7316a37630aee0f49361b4f613d423e769e6733a8d5b8c` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/leafbox_cv/fold_1/last.pt` | 19,286,554 | `146cb5c88ed0d659370d5b4224142806f9f118710f1216355413cd5b7da01247` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/leafbox_cv/fold_2/best.pt` | 19,286,554 | `82f011afdc7d2e61be1eac5b9e5d19d2507ff4c7fd369ba4e7091be8ebeb5b85` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/leafbox_cv/fold_2/last.pt` | 19,286,554 | `9fcbd50d2dd78ba3a8e75b858af57463a23e51f3ae167d1ba7254fe63e4aa4f7` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/leafbox_cv/fold_3/best.pt` | 19,286,554 | `ecedd90ac9606ea7b00b7ac794685a038e6a376169ceec84c837108716d94116` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/leafbox_cv/fold_3/last.pt` | 19,286,554 | `a946cb7051073f78941f4d9041d76cd2f6d5c41a351963cd9e23cc23ab826268` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/leafbox_cv/fold_4/best.pt` | 19,286,554 | `797951d4b93100a5aa6474aabbefd725a437c79613377ca943f94a8b1fca1f84` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/leafbox_cv/fold_4/last.pt` | 19,286,554 | `b75d31dae557f9e2f2ddb68f150cbe6357f5db14caf683e9da70a122ba2ef930` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/leafbox_cv/fold_5/best.pt` | 19,286,554 | `8e887d975a71477f1f6f246aaed7c9170ce74b3bdf6b6959937884bbc527ff94` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/leafbox_cv/fold_5/last.pt` | 19,286,554 | `bee0aa070630706aa16f75b802afe74ec44f66ee162bbde0b35939c9c3bb3e8a` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/leafbox_final/yolo11s.pt` | 19,313,732 | `85a76fe86dd8afe384648546b56a7a78580c7cb7b404fc595f97969322d502d5` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/leafbox_final/final/last.pt` | 19,286,554 | `14175892f9df0ef246745ba55a9780c82cf3058e1b585a54a51dc45daba66164` |
| `homefarm.C/runs/261123_foliage_leafseg_auto_draft/outputs/sam/ckpt/sam2.1_hiera_base_plus.pt` | 323,606,802 | `a2345aede8715ab1d5d31b4a509fb160c5a4af1970f199d9054ccfb746c004c5` |
