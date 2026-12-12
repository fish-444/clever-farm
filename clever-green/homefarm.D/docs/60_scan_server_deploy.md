# 식물장 스캔 서버 — 배포 준비 (2026-12-05, D68)

**아직 배포하지 않았습니다.** 호스팅 가입·계정 만들기·올리기는 하지 않았고, 소유자가 아래 5절을 정한 뒤에 합니다.
서버 코드: `api/scan_engine.py` (규칙과 모델), `api/run_server.py` (시작), 패키지 `api/requirements-scan.txt`.

## 1. 어디서든 돌리는 데 필요한 것

| 무엇 | 내용 |
|---|---|
| 파이썬 | 3.13 (지금 노트북 venv 와 같은 판) |
| 패키지 | `pip install -r api/requirements-scan.txt --extra-index-url https://download.pytorch.org/whl/cpu` (CPU 판 torch). GPU 가 있는 서버는 같은 판의 CUDA torch |
| 가중치 폴더 | `clever_green_models/` 하나: `manifest.json` + `canopy_detector_v14/last.pt` + `leaf_box_detector_v14/last.pt` (합쳐 약 37 MB) + 개체 측정의 잎 단계용 `leaf_stage_v1/final.pt` (약 43 MB, D114). git 과 OneDrive 밖. 노트북에서는 `C:\homefarm_data\clever_green_models\` |
| 코드 | `homefarm.D/api/` 폴더 (scan_engine.py, run_server.py, run_stub.py, scan_stub.py, supabase_auth.py, `__init__.py`). 시험용 엔진을 쓰려면 `mockup/demo/shelf_scan_fixture.json` 도 |
| 환경 변수 (이름만) | `CG_SCAN_ENGINE` (`real` 또는 `stub`, 기본 `real`), `CG_MODELS_DIR` (가중치 폴더), `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` (공개 값), `CG_ALLOWED_ORIGINS` (웹 주소, 쉼표로 여럿), `PORT`, `CG_HOST` (서버에서는 `0.0.0.0`, 노트북은 기본 `127.0.0.1`), `LEAF_STAGE_PROVIDER` (`local` 기본 \| `roboflow` \| `off`, D114) |
| 비밀 키 | **필요 없음.** 사진은 사용자 본인의 로그인 토큰으로 읽습니다 (RLS 가 그대로 지킴). 서비스 키·Roboflow 키를 이 서버에 두지 않습니다. 잎 단계는 우리 분류기(`LEAF_STAGE_PROVIDER=local`, 기본)가 내므로 **배포에 Roboflow 키가 필요 없습니다** (D114) |
| 시작 | `python api/run_server.py` (homefarm.D 폴더에서). 서버는 답만 하고 DB 에 쓰지 않습니다 (D64) |
| 상태 확인 | `GET /health` → `{"ok": true, "engine": "real", "models": {canopy, leaf, device, limits}}`. 가중치가 없거나 해시가 다르면 `ok: false` 와 이유, 스캔은 503 "분석 모델이 준비되지 않았어요" — **가짜 답으로 넘어가지 않습니다** |

`web` 쪽은 `NEXT_PUBLIC_ANALYSIS_URL` 을 서버 주소로 바꾸면 됩니다.

## 2. 이 노트북에서 잰 값 (CPU, 2026-12-05)

| 항목 | 값 |
|---|---|
| 모델 읽기 (시작) | 2.6–3.1 초 |
| 시작 후 메모리 | 약 330 MB (서버 프로세스) |
| 스캔 한 장 (브라우저가 줄인 사진, 긴 변 2048) | 첫 장 9–11 초 (예열), 그 뒤 **1.1–1.4 초** |
| 사진 8장 돌린 뒤 메모리 | 약 650–740 MB, 가장 높을 때 약 830–840 MB |
| GPU | 이 노트북에는 없음 (torch CPU 판) → GPU 시간은 재지 못함 |

잎 단계 분류기를 더하면 (2026-12-09, 이 노트북 CPU, torch 가 이미 올라온 프로세스에서 잼): 읽기 0.15 초, 메모리 +약 90 MB (읽은 직후),
잎 39장까지 돌린 뒤 +약 190 MB. 한 장 시간: 잎 9장(137장의 가운데값) 0.26 초, 23장 0.74 초, 39장 1.1 초 (잎 한 장에 약 30 ms).
`/v1/measure` 서버 전체로는 다시 재지 않았습니다.

뜻: **메모리 1 GB 짜리 서버는 빠듯하고, 2 GB 면 여유**가 있습니다. CPU 코어 수가 적은 작은 서버에서는 한 장에
몇 초 더 걸릴 수 있습니다 (이 노트북은 16 스레드 — 작은 서버에서는 재지 않았습니다). 한 번에 한 장씩만 분석합니다
(잠금 하나). 화면은 2분까지 기다립니다.

## 3. 호스팅 방법 (가격은 **확인 필요한 추정**)

| 방법 | 좋은 점 | 나쁜 점 | 월 비용 (추정, 확인 필요) |
|---|---|---|---|
| ① 늘 켜진 작은 서버 (VPS, 2 GB) | 늘 바로 답함, 예열 한 번 | 직접 관리 (업데이트·재시작) | 대략 5–15 달러 |
| ② 잠드는 컨테이너 (요청이 오면 깨어남) | 안 쓸 때 거의 무료 | 깨어날 때 모델 읽기 + 첫 장 예열 → 첫 스캔이 10–30 초 이상 걸릴 수 있음, 메모리 2 GB 설정 필요 | 쓰는 만큼, 적게 쓰면 0–10 달러 |
| ③ 노트북을 그대로 + 터널 | 돈 안 듦, 지금과 같음 | 노트북이 꺼져 있으면 스캔 안 됨 ("분석 서버에 연결할 수 없어요" 가 뜨고 사진은 저장) | 0 |

GPU 없는 서버에서도 한 장 1–3 초 정도로 예상합니다 (이 노트북 CPU 기준 추정). GPU 서버는 이 두 모델에는 필요 없고 비쌉니다.

## 4. 가중치를 옮기는 법 (GitHub 없이, D52)

- 가중치 폴더를 통째로 복사합니다 (zip 하나, 약 35 MB): USB, 서버로 `scp`, 또는 컨테이너 이미지에 넣기.
  OneDrive·GitHub 에는 올리지 않습니다.
- 서버는 시작할 때 `manifest.json` 의 sha256 과 파일을 맞춰 봅니다. 다르면 `/health` 에 이유가 나오고 스캔을 하지 않습니다.
- **새 모델 판으로 바꾸기**: 새 가중치를 `<폴더>/<모델 이름>/` 에 넣고 `manifest.json` 의 `file`, `sha256`, `version`,
  `score`, `limits`, `copied_on`, `source` 를 고친 뒤 서버를 다시 시작합니다. 옛 폴더를 남겨 두면 `CG_MODELS_DIR`
  만 바꿔 되돌릴 수 있습니다. 스캔 답의 `engine` 에 모델 이름·판·해시 앞 8자리가 남아 어느 판의 답인지 알 수 있습니다.

## 5. 배포 전에 소유자가 정할 것

1. **어디에** (위 ①·②·③) 와 **한 달 비용 한도**.
2. **웹 주소** (실제 사이트의 주소) → `CG_ALLOWED_ORIGINS` 에 넣을 값. 지금은 `http://localhost:3000` 만.
3. ~~Roboflow 를 서버에서 부를지~~ — **정해짐 (소유자 2026-12-09, D114): 부르지 않습니다.** 잎 단계는 우리 분류기가 냅니다. `LEAF_STAGE_PROVIDER=roboflow` 는 비교용으로만 남아 있고, 그때만 키(`ROBOFLOW_API_KEY_ALOCASIA`, 서버 환경 변수)가 필요합니다.
4. 웹 (Vercel 등) 배포 방법 — D52 로 GitHub 이 없으므로 따로 정해야 함 (1-C 에서 열린 문제 그대로).
5. 사진 크기 한도 20 MB (제안값). 브라우저가 긴 변 2048 로 줄여 보내므로 보통 1 MB 안팎입니다.

## 6. 등록 전용 출시 (2026-12-09, D110·D111) — 준비만, 배포는 안 함

**환경 변수**

| 이름 | 값 | 뜻 |
|---|---|---|
| `CG_RELEASE` | `registration` | `/v1/measure` 를 붙이지 않음. SAM·Roboflow·측정 코드를 불러오지 않음 |
| `SCAN_FINDER` | `plant_finder`(기본, D116) \| `v14` | 찾기 모델. plant finder 는 manifest 항목이 있어야 함 |
| `SCAN_LEAF_COUNT` | `on` \| `off` — 기본은 `CG_RELEASE=full` 이면 `on`, `registration` 이면 `off` (D120) | 잎 수 모델(leaf v14)을 올릴지. 등록에는 필요 없음(D97) |
| `CG_MODELS_DIR` | 가중치 폴더 | `manifest.json` + 파일들 |
| `HOMEFARM_C_PATH` | homefarm.C 경로 | 모양 단계에 `phone_analysis/shape_suggest.py` 한 파일만 필요 |
| 웹 `NEXT_PUBLIC_RELEASE` | `registration` | 기록·분석 화면을 감춤 |

**보낼 파일**

| 파일 | 크기 | 상태 |
|---|---|---|
| `canopy_detector_v14/last.pt` | 약 19 MB | manifest 에 있음 |
| `leaf_box_detector_v14/last.pt` | — | `SCAN_LEAF_COUNT=off` 면 필요 없음 |
| `plant_finder_v1/last.pt` | 19,263,514 B, sha256 `55e2c3cb…68ed94` | manifest 와 `registry.json` 에 등록함 (2026-12-09, 소유자 yes). 임계값은 자리값 |
| `shape_probe_v2/shape_probe.npz` + `shape_suggester.json` | 57,422 B, sha256 `8849fe70…2ee3ac` | manifest 에 있음 (role `shape_probe`, 2026-12-10, D119). 18 모양. `registry.json` 에도 등록함 (2026-12-10, 소유자 yes) |
| `bioclip2/open_clip_config.json` + `open_clip_model.safetensors` (BioCLIP 2, `imageomics/bioclip-2` revision `2957b322`) | 1,710,517,724 B, sha256 `b7b2bf6f…f7dfef` | manifest 에 있음 (role `shape_embed`, 2026-12-09 소유자 승인, D118). 서버는 이 폴더만 읽고 내려받지 않음. `registry.json` 에도 등록함 (2026-12-10, 소유자 yes) |

**새 패키지 (소유자 승인 2026-12-09):** 모양 단계는 `open_clip_torch` 가 있어야 함. `api/requirements-scan.txt` 에 `open_clip_torch==4.2.2` (Kaggle 노트북이 돈 날의 최신, 이 PC venv 와 같음).

**필요 없는 것:** Roboflow 키, SAM 가중치, `LEAF_STAGE_PROVIDER`, `farm.db`.

**이 노트북에서 잰 값 (CPU, 2026-12-09, `mockup/demo/photos/shelf_example.jpg` 1200×900, 식물이 10개인 사진은 아님)**

| 설정 | 올리는 시간 | 첫 사진 | 다음 사진 | 메모리(RSS) | 찾은 상자 |
|---|---|---|---|---|---|
| v14 + 잎 수 | 2.5 s | 2.61 s | 0.55 s | 671 MB | 1 |
| v14, 잎 수 끔 | 2.2 s | 2.11 s | 0.21 s | 542 MB | 1 |
| plant finder, 잎 수 끔 | 2.3 s | 2.36 s | 0.24 s | 573 MB | 6 |

**모양 단계를 켠 값 (같은 노트북·같은 사진, plant finder 상자 6개, torch 스레드 8, 2026-12-09).** 머리 파일은 아직 없어 크기만 같은 대역(무작위 값)으로 잼 — 시간·메모리는 머리 값과 상관없음.

| 설정 | 스캔 (다음 사진) | 모양 첫 요청 (모델 올림 포함) | 모양 다음 요청 (상자 6개) | 상자 1개 | 메모리(RSS) 스캔만 → 모양 뒤 | 가장 높았던 메모리 |
|---|---|---|---|---|---|---|
| plant finder, 잎 수 끔 | 0.55 s | 16.1 s | 9.5 s | 2.2 s | 481 → 2,313 MB | 3,970 MB |
| plant finder + 잎 수 | 1.49 s | 18.8 s | 6.6 s | 1.1 s | 658 → 2,511 MB | 4,098 MB |

- 모양 시간은 상자 수에 비례(상자당 약 1.1–1.6 s). 두 줄의 차이는 PC 의 다른 일 때문(한 번씩만 잼).
- 가장 높았던 메모리(약 4 GB)는 모델을 올리는 순간. 그 뒤는 약 2.5 GB. **RAM 은 4 GB 로는 모자라고 8 GB 가 필요.**
- 실제 머리 파일(2026-12-10)로 같은 사진: `shape_status` `ok`, 상자 6개 중 5개 넓은 잎·1개 고사리, 모두 0.5 이상(자동).
- 모델은 첫 모양 요청 때 올라감(서버 시작 때가 아님). 시작할 때 네트워크는 쓰지 않음.

## 7. Cloud Run 준비 (2026-12-11, D127) — 파일만, 배포는 안 함

순서와 설정은 `deploy/cloudrun/README.md`, `deploy/cloudrun/service.yaml`, `api/Dockerfile`.

**잰 값 (노트북 CPU, 컨테이너 아님 — Docker 가 없어 컨테이너 측정은 아직)**

| 무엇 | 값 | 어디서 |
|---|---|---|
| 서버 시작 → `/health` ok (finder 만) | 4.7–5.8 초 | staging 폴더를 파이썬으로 실행, 디스크 캐시 따뜻함 |
| 서버 시작 → 모양 모델까지 (`CG_SHAPES_PRELOAD=block`) | 6.2 초 | 같음 |
| 첫 스캔 `/v1/scan` (서버 시작 직후) | 6.8 초 | 프롬프트 7 R1 |
| 그 뒤 `/v1/scan` | 1.4–2.8 초 | 프롬프트 7 R2·R3 |
| `/shapes` 첫 번 (모델 올리기 포함) | 16.9 초 (상자 11개) | 프롬프트 7 R1 |
| `/shapes` 그 뒤 | 12.6–15.7 초 (상자 11–12개) | 프롬프트 7 R2·R3 |
| 서버 최대 메모리 | 3.8 GB (Windows peak working set) | 프롬프트 7 |

- 모양 단계가 가장 느리고, 모델 올리기가 아니라 **추론**이 대부분입니다. 미리 올리기로 줄어드는 것은 1–2 초.
- Cloud Run 은 디스크 캐시가 차갑고 (1.7 GB 를 읽고 sha256 확인) vCPU 가 2개라 위 값보다 느릴 수 있습니다. **컨테이너에서 4 GiB / 2 GiB 로 다시 재야** 메모리와 제한 시간을 정할 수 있습니다.
- 최대 3.8 GB 는 4Gi 한도에 가깝습니다. 2 GiB 로는 모양 단계가 들어가지 않을 가능성이 높습니다 (추정, 재지 않음).

