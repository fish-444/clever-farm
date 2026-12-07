# CLEVER-FARM

Private. Code only; data and models are kept separately (see [`DATA_MANIFEST.md`](DATA_MANIFEST.md)).

| Folder | What it is | Details |
|---|---|---|
| `clever-garden/homefarm.A/` | Device: Raspberry Pi rig, camera calibration, capture, scan | `clever-garden/homefarm.A/README.md` |
| `clever-garden/homefarm B/` | Virtual mockup of the device (MATLAB / Simulink) | `clever-garden/homefarm B/docs/` |
| `clever-green/homefarm.C/` | Phone-photo analysis (alocasia / foliage detectors, old demo app) | `clever-green/homefarm.C/README.md` |
| `clever-green/homefarm.D/` | CLEVER-GREEN web service: Next.js `web/`, FastAPI `api/`, Supabase `supabase/` | `clever-green/homefarm.D/README.md` |

## How this repository is filled

The working folders live on the owner's laptop (`...\홈팜\homefarm.*`). This repository is an upload copy
at `C:\homefarm_data\clever-farm\`, refreshed by:

```powershell
powershell -ExecutionPolicy Bypass -File C:\homefarm_data\clever-farm\sync_clever_farm.ps1 -Message "what changed" -Push
```

The script copies the four folders without data, weights, caches or secret files, refuses to commit if an
`.env` file, weight file, database or a file over 50 MB slipped in, then commits (and pushes with `-Push`).
History started fresh on 2026-12-07 (decision D75 in `clever-green/homefarm.D/docs/decisions.md`);
the older git history of each folder stays on the laptop.

## How to run (short)

- **D web**: `cd clever-green/homefarm.D/web; npm install; npm run dev` — needs `web/.env.local` made from `web/.env.example`.
- **D scan server**: `python clever-green/homefarm.D/api/run_server.py` with the variables below; weights from `CG_MODELS_DIR`.
- **C**: see `clever-green/homefarm.C/README.md` (Python venv, `requirements.txt`).
- **A**: `pip install -r requirements-*.txt`, tests with `pytest`; Pi steps in `docs/step1_runbook.md`.
- **B**: open MATLAB, run `simulink/build_homefarm_b_mockup.m`, tests `simulink/tests/run_all_tests.m`.

## Environment variables (names only — values never go in this repository)

| Where | Names |
|---|---|
| D `web/.env.local` | `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, `NEXT_PUBLIC_ANALYSIS_URL`, `DEMO_OPEN_FIXTURE_ROUTES`, `SUPABASE_SECRET_KEY`, `KAKAO_ADMIN_KEY` |
| D scan server | `CG_SCAN_ENGINE`, `CG_MODELS_DIR`, `CG_HOST`, `PORT`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` |
| C demo app | `ROBOFLOW_API_KEY`, `ROBOFLOW_API_KEY_ALOCASIA`, `ROBOFLOW_WORKSPACE`, `ROBOFLOW_WORKFLOW_ID`, `FARM_PORT`, `FARM_DB`, `PHOTO_DIR`, `FARM_ENGINE` |
| A | see `.env.bot.example`, `deferred/.env.llm.example`, `config/config.example.json` |

Real keys stay on the laptop / in a password manager.

## 데이터와 모델

GitHub에는 사진·라벨·데이터셋·학습 결과·가중치가 없습니다. **보관 장소: 위치 정하는 중.**
지금은 모두 주인의 노트북에 있습니다. 목록·크기·sha256: [`DATA_MANIFEST.md`](DATA_MANIFEST.md).
스캔 서버가 쓰는 가중치 두 개(`canopy_detector_v14`, `leaf_box_detector_v14`)는 `CG_MODELS_DIR` 폴더에 두면 됩니다.
