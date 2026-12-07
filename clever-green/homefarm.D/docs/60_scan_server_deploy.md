# 식물장 스캔 서버 — 배포 준비 (2026-12-05, D68)

**아직 배포하지 않았습니다.** 호스팅 가입·계정 만들기·올리기는 하지 않았고, 소유자가 아래 5절을 정한 뒤에 합니다.
서버 코드: `api/scan_engine.py` (규칙과 모델), `api/run_server.py` (시작), 패키지 `api/requirements-scan.txt`.

## 1. 어디서든 돌리는 데 필요한 것

| 무엇 | 내용 |
|---|---|
| 파이썬 | 3.13 (지금 노트북 venv 와 같은 판) |
| 패키지 | `pip install -r api/requirements-scan.txt --extra-index-url https://download.pytorch.org/whl/cpu` (CPU 판 torch). GPU 가 있는 서버는 같은 판의 CUDA torch |
| 가중치 폴더 | `clever_green_models/` 하나: `manifest.json` + `canopy_detector_v14/last.pt` + `leaf_box_detector_v14/last.pt` (합쳐 약 37 MB). git 과 OneDrive 밖. 노트북에서는 `C:\homefarm_data\clever_green_models\` |
| 코드 | `homefarm.D/api/` 폴더 (scan_engine.py, run_server.py, run_stub.py, scan_stub.py, supabase_auth.py, `__init__.py`). 시험용 엔진을 쓰려면 `mockup/demo/shelf_scan_fixture.json` 도 |
| 환경 변수 (이름만) | `CG_SCAN_ENGINE` (`real` 또는 `stub`, 기본 `real`), `CG_MODELS_DIR` (가중치 폴더), `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` (공개 값), `CG_ALLOWED_ORIGINS` (웹 주소, 쉼표로 여럿), `PORT`, `CG_HOST` (서버에서는 `0.0.0.0`, 노트북은 기본 `127.0.0.1`) |
| 비밀 키 | **필요 없음.** 사진은 사용자 본인의 로그인 토큰으로 읽습니다 (RLS 가 그대로 지킴). 서비스 키·Roboflow 키를 이 서버에 두지 않습니다 |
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
3. **Roboflow 를 서버에서 부를지** — 지금 스캔은 부르지 않습니다 (키·인터넷 필요, 등록에 필요 없음). 부르게 되면 키는 서버 환경 변수로만.
4. 웹 (Vercel 등) 배포 방법 — D52 로 GitHub 이 없으므로 따로 정해야 함 (1-C 에서 열린 문제 그대로).
5. 사진 크기 한도 20 MB (제안값). 브라우저가 긴 변 2048 로 줄여 보내므로 보통 1 MB 안팎입니다.
