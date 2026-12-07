# 80. GitHub 업로드 점검 (homefarm A·B·C·D)

날짜: 2026-12-07 · 프롬프트: `prompts/CLI_PROMPT_CLEVER_FARM_GITHUB_PRIVATE_REPOS_CODE_ONLY_DATA_SEPARATE_2026-12-07.md`
상태: **올림 끝 (2026-12-07).** 결과는 맨 아래 §7.

주인이 대화로 정한 것 (2026-12-07): 올릴 곳은 **`https://github.com/fish-444/clever-farm`** 하나.
그 안을 **clever-garden** (A + B) 와 **clever-green** (C + D) 두 갈래로 나눈다.
확인: 이 저장소는 **비공개(PRIVATE)** 이고 **비어 있음**. 로그인 계정은 `fish-444` (주인이 직접 로그인해 둔 것).

## 1. git 상태

| 폴더 | git? | git 폴더 위치 | 원격 | 브랜치 | 커밋 수 | 커밋 안 된 변경 |
|---|---|---|---|---|---|---|
| homefarm.A | 예 | 폴더 안 `.git` | 없음 | `main`, `step1`(지금 이것, main보다 1커밋 앞) | 6 | **51개** (수정 41 + 새 파일 10) |
| homefarm B | 예 | 폴더 안 `.git` | 없음 | `main` | 2 | **30개** (Simulink 스크립트·시험 결과) |
| homefarm.C | **아니오** | — | — | — | 0 | (전부 처음) |
| homefarm.D | 예 | `C:\homefarm_data\clever_green_dev\git` | 없음 | `main` + 작업 브랜치 `claude/cli-prompt-nextjs-build-b3f1f6` | 24 | main: 새 프롬프트 7개 |

주의할 것:

- **D의 작업 브랜치가 main에 안 합쳐져 있습니다.** `.claude/worktrees/cli-prompt-nextjs-build-b3f1f6` 에
  D69–D73 커밋 5개(휴지통·데이터 내보내기·복원 등)가 있고, 그 위에 커밋 안 된 변경 10개가 더 있습니다
  (decisions.md는 D74까지). 다른 작업이 아직 진행 중이거나 멈춘 상태로 보입니다.
- **C의 원본 저장소:** `homefarm.C/_ref/non-competitive/` 가 GitHub `fish-444/non-competitive` 를 받아 둔
  **중첩 저장소**입니다(커밋 55개, 원격 브랜치 6개). `homefarm.C/alocasiafarm/alocasia-farm/` 은 거기서
  복사해 온 코드이고 **git이 없습니다**(중첩 저장소 아님). `_ref/` 는 이미 C의 `.gitignore` 에 들어 있습니다.

## 2. 크기 (코드 / 데이터)

| 폴더 | 전체 | 코드로 올릴 것(대략) | 데이터라서 빼는 것 |
|---|---|---|---|
| homefarm.A | 4.7 MB | 약 3 MB | `data/`, `models/`, `logs/` (지금은 거의 빔) |
| homefarm B | 46 MB | 약 5 MB | `simulink/results/` 약 38 MB (가장 큰 것 `20261127_122544_modes` 25.7 MB), `simulink/slprj/`, `simulink/tests/slprj/` 3 MB, `runs/` 0.5 MB, `_backup_2026-11-22_before_hw_sync/` |
| homefarm.C | **7.2 GB** | 약 6 MB (`alocasiafarm` 1.9, `phone_analysis` 1.0, `tests` 1.7, `docs`, `config`, `model1`) | 아래 표 |
| homefarm.D | 13 MB (node_modules·.next 빼고) | 약 13 MB | `node_modules/`, `.next/`, `rig_3d.gif` 2.1 MB(선택), `docs/ui_screens/` 5.9 MB(스크린샷, 선택) |

C의 데이터 폴더 (전부 GitHub 제외):

| 폴더 | 크기 | 내용 |
|---|---|---|
| `data/` | 4.8 GB | `crops/foliage_canopy_v1` 3.2 GB, `phone/tomato_tray_2026-10` 984 MB, `roboflow/find_old_leaf_v14_coco` 211 MB, `labels/foliage_leaf_mask` 191 MB, `phone/alocasia_2026-07_08` 100 MB |
| `runs/` | 1.9 GB | `261123_foliage_leafseg_auto_draft` (outputs 1.0 GB + kaggle 619 MB, 가중치 포함) |
| `models/` | 748 MB | `sam2.1_hiera_base_plus.pt` 324 MB, `canopy_detector_v14` 212 MB, `leaf_box_detector_v14` 213 MB (각 fold별 best/last.pt 19 MB) |
| `model2/runs/` | 110 MB | `261206_raw_extract*` 결과(사진·`color_maps.npz` 12 MB짜리 여러 개) |
| `app_data/` | 0.9 MB | `farm.db` (앱 기록) |
| `_ref/` | 3 MB | 남의 원본 저장소 사본 |

10 MB 넘는 파일은 모두 위 데이터/가중치 폴더 안에 있고, 코드 폴더에는 없습니다.

## 3. 비밀값 검사

방법: **gitleaks 8.30.1** (단독 실행 파일, `C:\homefarm_data\tools\gitleaks\`), 기본 규칙 전부.

| 대상 | 결과 |
|---|---|
| A, B, D의 **모든 커밋**(`--all`, D는 작업 브랜치 포함) | 없음 |
| `_ref/non-competitive` 의 모든 커밋 | 없음 |
| A, B 현재 파일 | 없음 |
| C 현재 파일 | 2건 — `alocasiafarm/alocasia-farm/test_homefarm_demo.py` 32–33줄 `KEY_TOMATO`, `KEY_ALOCASIA`. **시험용 가짜 값**(진짜 키 아님) → 막을 이유 없음 |
| D 현재 파일 | 2건 — `web/.env.local` (본 폴더와 작업 브랜치 폴더) 의 Supabase **publishable 키**. 공개용 키라 막는 대상 아님. 게다가 `.env.local` 은 올리지 않음 |

그 밖에 이름으로 찾은 것:

- `homefarm.C/alocasiafarm/alocasia-farm/farm_env.bat`: 키 칸이 **비어 있음**. 그래도 규칙대로 올리지 않음.
- `api.txt`: 네 폴더 안에는 없음(열지 않음).
- `.env.example` 류(A의 `.env.bot.example`, `deferred/.env.llm.example`, D의 `web/.env.example`)는 올림.
- SSH 키, `kaggle.json`, `*.pem` 없음. `*.db` 3개(`app_data/farm.db`, `runs/` 안 2개)는 데이터로 제외.
- 목록만 (막지 않음): Supabase 프로젝트 주소 `ofstskcqwcouyltcnvpf.supabase.co`, Roboflow 작업 공간 이름 `s-workspace-br86f`, Kakao 앱 번호.

**진짜 비밀값은 찾지 못했습니다.** 그래서 "키 재발급 vs 새 첫 커밋" 질문은 필요 없습니다.

## 4. 개인 정보 (나중에 공개할 때만 문제)

- 윈도 사용자 이름이 든 경로 `C:\Users\sho36\...`: A 3개, C 6개, D 14개 파일 (주로 문서·프롬프트).
- 라즈베리 파이 주소/이름(`pi@...`, `*.local`, 예: `gusdn@cleverfarm.local`): A 5개, C 2개, D 13개 파일.
- 직접 찍은 사진: C `data/`, `model2/runs/` (안 올림), D `docs/ui_screens/`·`mockup/demo` (화면 캡처·예시 사진, 올림 예정).
- 이메일 주소: 코드 폴더에는 없음.

## 5. 제안

### 5-1. 저장소 모양 (주인이 정함: clever-farm 하나에 두 갈래)

추천: **`main` 브랜치 하나, 맨 위 폴더 두 개.**

```
clever-farm/
  clever-garden/homefarm.A/   homefarm B/
  clever-green/homefarm.C/    homefarm.D/
  README.md   DATA_MANIFEST.md   .gitignore
```

- 다른 방법 ① 브랜치 두 개(`clever-garden`, `clever-green`): 한쪽만 받기 쉽지만, GitHub 첫 화면엔 한 브랜치만 보이고 "main만 푸시" 원칙과 안 맞음.
- 다른 방법 ② 저장소 두 개: 처음 계획과 같지만 주인이 clever-farm 하나를 골랐음.

### 5-2. 기존 기록 (A, B, D)

- **추천: 기록 유지 (subtree).** 업로드 전용 폴더 `C:\homefarm_data\clever-farm\` (OneDrive 밖)에 저장소를 만들고,
  `git subtree add` 로 A·B·D 각 main을 해당 폴더 아래로 가져옵니다. 커밋 기록이 그대로 남습니다.
  C는 기록이 없으니 먼저 C에 git을 켭니다(D처럼 git 폴더는 `C:\homefarm_data\` 아래).
  잃는 것: 커밋 해시가 바뀜, A의 `step1` 같은 곁가지 브랜치는 main에 넣은 것만 감.
  이후 올릴 때: 각 폴더에서 커밋 → 업로드 폴더에서 `git subtree pull` 4번 → push (짧은 스크립트로 만들 수 있음).
- 다른 방법: **새로 시작** — 지금 파일을 한 번에 첫 커밋으로. 가장 단순하지만 GitHub엔 기록이 없음(기록은 이 PC에만).

### 5-3. 먼저 정리할 것 (올리기 전에)

- A: `step1` 브랜치 + 커밋 안 된 51개 → 커밋해서 올릴지.
- B: 커밋 안 된 30개 → 커밋해서 올릴지.
- D: 작업 브랜치(D69–D73 + 커밋 안 된 10개) → 그 작업을 끝내고 main에 합친 뒤 올릴지, 지금 main만 올릴지.

### 5-4. `.gitignore` (저장소 맨 위 하나 + 각 폴더 기존 것 유지)

추가로 막을 것: `data/`, `runs/`, `models/`, `model2/runs/`, `app_data/`, `_ref/`, `_backup*/`, `simulink/results/`,
`slprj/`, `*.slxc`, `*.pt *.pth *.onnx *.safetensors *.npz`, `node_modules/`, `.next/`, `.venv/ venv/`, `__pycache__/`,
`.pytest_cache/ .ruff_cache/`, `.env*`(단 `!.env*.example`), `farm_env.bat`, `api.txt`, `*.db`,
`.claude/settings.local.json`, `.claude/worktrees/`, `*.log`, 10 MB 넘는 GIF·영상.

### 5-5. 데이터·모델 보관 장소 (이번에는 올리지 않음)

크기: 사진·라벨 약 4.8 GB, 학습 결과 약 2 GB, 가중치(쓰는 것만) `canopy v14` + `leaf v14` best.pt 각 19 MB + SAM 324 MB.

| 방법 | 좋은 점 | 아쉬운 점 |
|---|---|---|
| **A. Hugging Face 비공개 모델 저장소 (가중치) + Google Drive (사진·라벨)** — 추천 | 서버가 토큰 하나로 `hf_hub_download` 로 가중치를 받음. 무료, 비공개 기본, 파일당 큰 용량 OK | 계정·토큰 2개 관리 |
| B. Kaggle 비공개 데이터셋 (전부) | C가 이미 씀, 무료, 데이터셋당 큰 용량 OK | 서버가 받으려면 Kaggle 키 필요, 버전마다 전체 재업로드 |
| C. Google Drive 하나에 전부 | 가장 익숙함, 15 GB 무료 칸에 들어감(7 GB) | 서버가 자동으로 받기 불편, 버전 관리 없음 |

## 6. 주인에게 물을 것

1. 저장소 안 모양: 폴더 두 개(추천) / 브랜치 두 개
2. 기록: 유지(subtree, 추천) / 새로 시작
3. 커밋 안 된 작업(A 51, B 30, D 작업 브랜치): 커밋·합친 뒤 올림 / 지금 커밋된 것만
4. 데이터 보관 장소: A / B / C / 나중에 ("위치 정하는 중"으로 적음)

## 7. 결과 (2026-12-07)

주인 답: 폴더 두 개 / **새로 시작** / 커밋 안 된 작업은 커밋·합친 뒤 올림 / 데이터 장소는 나중에.

한 일:

1. A: 커밋 `f635957` (step1 브랜치, 56개). B: 커밋 `bda7676` (47개). D: 작업 브랜치에 `1cf2fc9` 커밋 후 main 에 합침(빨리 감기), 프롬프트 7개 `1f7feb8`, 이 문서와 D75 `1c1b4e7`. C 는 git 없이 그대로.
2. 업로드용 사본 `C:\homefarm_data\clever-farm\` (OneDrive 밖) 을 만들고, `sync_clever_farm.ps1` 로 네 폴더를 데이터·가중치·캐시·비밀 파일 없이 복사. 스크립트는 `.env`·가중치·`*.db`·50 MB 넘는 파일이 끼면 커밋을 거절함.
3. 맨 위 `README.md` (실행 방법, 환경 변수 이름, "데이터와 모델: 위치 정하는 중"), `DATA_MANIFEST.md` (데이터 폴더 크기, 가중치 50개 sha256), `.gitignore`.
4. 첫 커밋 `2c7f678` 를 **https://github.com/fish-444/clever-farm** `main` 에 푸시.

GitHub 에서 확인: **PRIVATE**, 파일 769개, 가장 큰 파일 2.1 MB (`rig_3d.gif`), `.env` 는 `*.example` 3개뿐, 가중치·`*.db`·데이터 폴더 없음. 새 커밋을 gitleaks 로 다시 검사: C 의 시험용 가짜 키 2건만.

GitHub 에 없는 것 (노트북에만 있음, 외부 백업 없음): C `data/` 4.8 GB, `runs/` 1.9 GB, `models/` 748 MB, `model2/runs/` 110 MB, `app_data/`, `_ref/`; B `simulink/results/` 38 MB, `runs/`, `_backup_…`; 스캔 서버 가중치 `C:\homefarm_data\clever_green_models\`; 모든 `.env.local`, `farm_env.bat`.

다음에 올릴 때: 각 폴더에서 작업 → `powershell -ExecutionPolicy Bypass -File C:\homefarm_data\clever-farm\sync_clever_farm.ps1 -Message "무엇을" -Push`.

### 나중에 공개하려면 (체크리스트)

- [ ] `C:\Users\sho36\…` 경로 지우기 (A 3, C 6, D 14개 파일)
- [ ] 파이 주소·사용자 이름 (`gusdn@cleverfarm.local` 등) 지우기 (A 5, C 2, D 13개 파일)
- [ ] D `docs/ui_screens/`, `mockup/demo/photos/` 의 사진이 공개돼도 되는지
- [ ] Supabase 프로젝트 주소·Kakao 앱 번호·Roboflow 작업 공간 이름을 문서에서 뺄지
- [ ] 라이선스 정하기 (`yolo11s` 는 AGPL-3.0, 그 결과물 배포 조건 확인)
- [ ] 공개 직전 gitleaks 다시 돌리기
