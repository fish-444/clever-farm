# Homefarm mockup (homefarm.A)

Software for a homefarm mockup: 50 x 30 cm growing bed, Raspberry Pi 4, 2 top-down USB cameras,
2 AHT20 temperature/humidity sensors. Developed on a Windows PC, deployed to the Pi later.

- `pi/` — code that runs on the Pi: drivers in `pi/hw/`, `main`, `sensor`, `led_switch`, bench check `hw_check` (camera capture still a stub)
- `pc/` — runs on the Windows PC: `pull_photos.py` copies new photos from the Pi over SSH (read-only)
- `deferred/` — out of scope since 2026-11-16 (LLM agent, Pi upload)
- `calib/` — camera calibration tools (PC side: settings lock, `intrinsics`, cross-lane `stereo`, `rail`, marker strips and survey, step block, status) and results `calib/<calib_id>.json`; guide: `docs/calibration.md`
- `scan/` — manual multi-position scans on the gantry rig (plan, run, poses, COLMAP export); guide: `docs/scan.md`, frames: `docs/frames.md`
- `.agents/` — Antigravity rule and workflow for running the calibration (seven steps); its log: `logs/antigravity_LOG.md`
- `scan/` — scan plan / run / capture loop / poses / bundle adjustment / COLMAP export (guide: `docs/scan.md`)
- `phone/` — camera-free mode: pot positions from up to 3 phone photos (guide, Korean: `docs/phone_mode.md`)
- `pi/hw/` — hardware: timed DC rail, MG90S servo tilt + interlock, relay lamp, AHT20, HC-SR04+ (sim versions for tests)
- `homefarm_analysis/` — "photos in, numbers out"; runs on the Windows PC
- `config/` — example config and its schema
- `docs/` — decisions (`decisions.md`), design (`homefarm_step1_structure_2026-11-16.md`), data formats, licences

Rules for coding agents: `AGENTS.md`.

## Step 1 run order

Owner guide (Korean): [`docs/step1_runbook.md`](docs/step1_runbook.md): prompt order, every
command in order, and the hand work. Wiring: `docs/wiring.md`; Pi setup: `docs/pi_setup_hw.md`.

## Python

Target: Python 3.11 (`python_requires >= 3.11`, matches Raspberry Pi OS Bookworm).
The PC venv lives outside OneDrive, at `%LOCALAPPDATA%\venvs\homefarm`. Versions: `docs/env_pc.md`.

## Use (PowerShell, from this folder)

```powershell
. scripts\activate.ps1     # note the leading dot
ruff check .
pytest -q
python -m pc.pull_photos --config config/config.json --dry-run
```
