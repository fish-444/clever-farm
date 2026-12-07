# Claude Code task — Homefarm mockup: initial files and PC environment

Paste this whole file as the first message in Claude Code, started in:

```
C:\Users\sho36\OneDrive\작업물저장소\홈팜\homefarm.A
```

---

## 1. Context

- This repository holds the software for a homefarm mockup: a 50 × 30 cm growing bed, a Raspberry Pi 4,
  2 top-down USB cameras (stereo, diagonal baseline about 22.4 cm), 2 AHT20 temperature/humidity sensors,
  and 2 possible lighting variants.
- Code is **developed on this Windows PC** and later deployed to the Pi. **This task is PC only.**
- The owner does not write code. Keep every explanation short and plain.
- Design reference: `docs/homefarm_step1_structure_2026-11-16.md` (the owner will place it there).
  Read it first if present. If it is missing, continue with this file and tell me at the end.

## 2. Scope of this task

Do:
1. Check the tools on this PC.
2. Create the folder tree, rule files, config example and schema, data-format examples.
3. Create **stub modules** (signatures, docstrings, `TODO`, no hardware calls).
4. Implement only: `config_loader.py` (load + validate) and fake hardware classes for PC simulation.
5. Create a Python environment, install light dependencies, run tests, make the first git commit.

Do not:
- Connect to, SSH into, or deploy to the Raspberry Pi. No `ssh`, `scp`, `rsync`.
- Touch real cameras, GPIO, I2C or serial ports on this PC.
- Install heavy ML packages (`torch`, `ultralytics`, `sam2`, `onnxruntime`, `google-antigravity`).
  List them in `requirements-models.txt` only.
- Create, read or print secrets. Create `.env.*.example` templates with empty values only.
- Add features not listed here (no web dashboard, no fan/pump control, no 3D reconstruction).
- Push to any remote. Delete or overwrite existing files without asking.

If the folder is not empty, list what is there and ask before changing anything.

## 3. Step 0 — check the PC (report, do not fix silently)

Run in PowerShell and report the results in a short table:

```powershell
py -0p                 # installed Python versions
git --version
Get-Location
```

- Target Python: **3.11** (matches Raspberry Pi OS Bookworm). If 3.11 is missing, use 3.12 and say so; do
  not install Python yourself.
- If `git` is missing, stop and tell me.

## 4. Environment

- This folder is inside **OneDrive**. A virtual environment inside OneDrive causes sync problems.
  Create the venv **outside** it:

```powershell
py -3.11 -m venv "$env:LOCALAPPDATA\venvs\homefarm"
& "$env:LOCALAPPDATA\venvs\homefarm\Scripts\python.exe" -m pip install --upgrade pip
& "$env:LOCALAPPDATA\venvs\homefarm\Scripts\python.exe" -m pip install -r requirements-dev.txt -r requirements-analysis.txt
```

- Add `scripts/activate.ps1` that activates this venv, and say in `README.md` how to use it.
- Requirements files:

| File | Contents | Installed now |
|---|---|---|
| `requirements-pi.txt` | `smbus2`, `python-dotenv`, `requests`, `python-telegram-bot`, `jsonschema` (OpenCV comes from apt on the Pi: write that as a comment) | no |
| `requirements-analysis.txt` | `numpy`, `opencv-contrib-python` (ChArUco), `jsonschema`, `python-dotenv` | yes |
| `requirements-dev.txt` | `pytest`, `ruff` | yes |
| `requirements-models.txt` | `ultralytics`, `torch`, `sam2` (comment: AGPL-3.0 for Ultralytics, see `docs/licences.md`) | **no** |

Pin nothing yet except `python_requires` note in README. Record installed versions in
`docs/env_pc.md` (output of `pip freeze`).

## 5. Folder tree to create

```
homefarm.A/
├ AGENTS.md                  # shared rules for any coding agent (Claude Code, Antigravity)
├ CLAUDE.md                  # one line: @AGENTS.md  (plus Claude-specific notes, if any)
├ README.md                  # what this is, how to activate venv, how to run tests (short)
├ .gitignore                 # venvs, __pycache__, .env*, !.env.*.example, data/images/**, data/outbox/**, models/*.pt
├ .gitattributes             # * text=auto eol=lf  (code runs on Linux)
├ .env.llm.example           # GEMINI_API_KEY=
├ .env.bot.example           # TELEGRAM_BOT_TOKEN=  TELEGRAM_CHAT_ID=
├ config/
│  ├ config.example.json     # see §6
│  └ config.schema.json      # JSON Schema (draft 2020-12) for the same
├ pi/                        # code that will run on the Pi (stubs now)
│  ├ config_loader.py        # IMPLEMENT
│  ├ hw/
│  │  ├ base.py              # interfaces: Camera, TempHumSensor, LampSwitch
│  │  ├ fake.py              # IMPLEMENT: FakeCamera (reads tests/fixtures/images), FakeSensor, FakeLampSwitch
│  │  └ real.py              # stubs only: UsbCamera (by-path), Aht20 (bus, addr), GpioLamp (pin) — no imports of hardware libs at module top
│  ├ capture.py  sensor.py  led_check.py  led_switch.py  alert.py
│  ├ upload.py   results_inbox.py  main.py  approval.py
│  ├ agent.py    llm_client.py     telegram_bot.py
│  └ cron/crontab.example    # 0 9,17 * * * full run; */10 * * * * --sensor-only; * * * * * led_switch (gpio_mosfet only)
├ homefarm_analysis/         # "photos in, numbers out" — runs on Pi, PC or cloud unchanged
│  ├ __init__.py  run.py     # CLI: --capture --images --config --out (stub that writes a results JSON with status "not_implemented")
│  ├ calib.py  depth.py  height.py  grade.py  color.py
│  ├ detect.py               # the ONLY place a detector is called
│  ├ segment.py  model_registry.py
├ docs/
│  ├ data_formats.md         # §7
│  ├ licences.md             # SAM 2/2.1 Apache-2.0; YOLO11 AGPL-3.0 (product needs source release or paid licence); Roboflow export CC BY 4.0 (to be confirmed)
│  └ env_pc.md
├ data/                      # git-ignored content, keep folders with .gitkeep
│  ├ images/  outbox/  logs/  results/  alerts/  proposals/
├ calib/.gitkeep
├ models/.gitkeep            # weights are never committed
├ scripts/activate.ps1
└ tests/
   ├ fixtures/images/        # 2 small dummy JPGs (generate with numpy+cv2: gray background, one gray square)
   ├ fixtures/capture_example.json
   ├ test_config.py          # example config passes schema; missing key fails; unknown led.control fails
   ├ test_fake_hw.py         # fake camera returns image; fake sensor returns numbers; fake lamp records state
   └ test_imports.py         # every module imports without hardware libraries installed
```

Module stub rules:
- Each stub: module docstring (purpose, input, output, failure behaviour — copy from the step 1 doc),
  function signatures with type hints, `raise NotImplementedError("TODO: ...")`.
- No numbers in code. Every value comes from config.
- Hardware libraries (`smbus2`, `gpiozero`, `cv2.VideoCapture` on devices) are imported **inside**
  functions in `hw/real.py` only.
- `runtime.mode` in config: `"pi"` uses `hw/real.py`, `"pc_sim"` uses `hw/fake.py`.

## 6. `config/config.example.json` — draft keys

This is a draft. Step 2 will finalise it. Use these keys and values; put `null` where a value is not known
and add a `"_note"` string next to it.

| Key | Value |
|---|---|
| `schema_version` | `"0.1"` |
| `device_id` | `"homefarm-a"` |
| `runtime.mode` | `"pc_sim"` |
| `capture.times` | `["09:00", "17:00"]` |
| `capture.cameras` | `cam01`, `cam02`: `{"path": null, "_note": "/dev/v4l/by-path/... set on the Pi"}`, `width 1280`, `height 720`, `auto_focus false`, `auto_white_balance false`, `auto_exposure false` |
| `camera_plate` | `offsets_cm`: cam01 `[-10, -5]`, cam02 `[10, 5]`; `height_above_plant_top_cm 40`; `fov_deg {"diagonal": 70, "measured_h": null}` |
| `calibration.current_id` | `null` |
| `sensors` | `aht_upper {bus 1, address "0x38"}`, `aht_lower {bus 3, address "0x38", gpio_sda 23, gpio_scl 24}`, `interval_min 10`, `temp_offset 0`, `rh_offset 0`, `use_pressure false` |
| `led.control` | `"builtin_timer"` (allowed: `"builtin_timer"`, `"gpio_mosfet"`) |
| `led.gpio_pin` | `17` |
| `led.schedule` | `{"on": null, "off": null, "_note": "lamp hours not decided"}` |
| `led.color_temp_k` | `6500` |
| `led.bars` | `{"count": null, "position": "front_back", "tilt_deg": 30, "height_above_plant_top_cm": [12, 15]}` |
| `heights` | `rail_height_cm 12`, `pot_rails_cm [null, null, null, null, null]`, `bar_height_above_rail_cm null`, `plate_height_above_rail_cm null`, `history []` (date, field, old, new) |
| `grade.zones` | `["front", "centre", "back"]` |
| `grade.table` | A `d>=35` tilt 15; B `25<=d<35` tilt 20; C `17<=d<25` tilt `[25,30]`; D `10<=d<17` tilt `[30,35]` (target); E `d<10` |
| `grade.rules` | `consecutive_days 3`, `immediate_grades ["E"]`, `zone_diff_cm 5`, `max_empty_depth_ratio 0.5`, `plant_min_height_cm 1`, `top_percent 5`, `_validated false` |
| `alerts` | `temp_high_c 30`, `temp_low_c 15`, `rh_high_pct 85`, `rh_low_pct 40`, `disk_free_min_pct null`, `agent_silent_hours 24`, `channel "telegram"` |
| `upload` | `endpoint null`, `retry_min 30` |
| `agent.backend_order` | `["antigravity_sdk", "gemini_http", "ollama", "rules"]` |
| `agent.local_model` | `null` (`_note`: depends on Pi RAM) |
| `agent.allowed_proposals` | `["capture.times", "alerts.temp_high_c", "alerts.temp_low_c", "alerts.rh_high_pct", "alerts.rh_low_pct", "grade.table", "grade.rules"]` |
| `models` | list of `{name, version, file, sha256: null, input_size, classes, crop, licence}` for `truss_detector` (6 Roboflow classes, 880), `leaf_seg` (`M1_s0_best.pt`, tomato), `sam` (`sam2.1_hiera_tiny_leaflet_v5_4plants.pt`, tomato), `sam_stock` (lettuce, foliage); all `enabled: false` |

Schema rules: `led.control` enum; `agent.allowed_proposals` items must be existing key paths; no key
named like a secret (`*token*`, `*key*`, `*password*`) anywhere in config.

## 7. `docs/data_formats.md` — examples only

- `data/logs/sensor.csv`: `timestamp,sensor_id,temp_c,rh_pct,read_ok` — example row with `aht_upper`
  (not `dht_upper`).
- Capture JSON: `device_id, timestamp, images[{cam, file, sha256}], sensors, led_on, brightness,
  led_control, led_tilt_deg, heights, calib_id, config_hash, alerts, flags`.
- Results JSON: `capture_ref, host, calib_id, model_versions, config_hash, steps{depth, height, grade,
  color, detect, segment: {status, ...}}`. Heights as `height_cm_estimate` (overlap zone only) and
  `relative` (single-camera zones). Status values: `ok`, `skipped_no_model`, `discarded_empty_depth`,
  `failed`, `not_implemented`.
- Proposal JSON: `id, created, key_path, old, new, reason, label: "interpretation"`.
  Approval stored separately: `id, approved, by, at`.

Mark the whole file "draft — finalised in step 3".

## 8. `AGENTS.md` — rules for every coding agent (write these, English)

1. Read `docs/` before changing code. Ask when a design point is unclear; do not guess numbers.
2. All values live in `config/config.json`; never in code. Secrets live only in `.env.*`, never logged,
   never committed, never sent to a server.
3. The LLM agent (`pi/agent.py`) is read-only: it never writes config, never controls GPIO or lamps,
   never reads `.env.bot`. It writes only to `data/proposals/`.
4. Lamp switching is a fixed schedule rule in `led_switch.py`; nothing else touches GPIO 17.
5. Analysis code is "photos in, numbers out", host-independent; every result records model version,
   calib id and config hash.
6. Detector calls only through `homefarm_analysis/detect.py`. Tomato weights only on tomato pots.
7. Heights are `estimate` values; never present them or the grade table as validated.
8. One module at a time; each must pass its test before the next. Python 3.11, pathlib, LF endings.
9. No 3D reconstruction, no extra features, no remote push, no Pi access unless the task says so.
10. Reply to the owner in short Korean; write code, comments and docs in English.

## 9. Finish

1. Run: `ruff check .` and `pytest -q` with the venv Python. All must pass.
2. `git init`, add, first commit: `chore: initial scaffold (PC only)`. No remote.
3. Report to me **in short Korean**:
   - Step 0 table (Python, git versions)
   - Files created (count by folder)
   - Test result
   - Anything you skipped, assumed, or that needs my decision
