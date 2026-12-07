> **Note, 2026-11-16:** Superseded in part by docs/decisions.md D1–D5 (no LLM agent; the Windows PC
> is the analysis host and pulls photos from the Pi over SSH). Where the two differ, decisions.md wins.
> **Note, 2026-11-21:** the lamp is switched by a CFR-02 relay on GPIO17 (`led.control = relay`,
> D32; `gpio_mosfet` removed); no RTC, every log row carries `clock_synced` (D33). Wiring:
> `docs/wiring.md`.

> **Note, 2026-11-21 (step-1 pack):** the parts struck through below are superseded. Current run
> order and commands: [`docs/step1_runbook.md`](step1_runbook.md); decisions D1–D45 in
> `docs/decisions.md` win where this file differs.

# Homefarm mockup — Step 1: Structure and module list

Version 1, 2026-11-16. Follows `새세션 프롬프트 v2` (§10, step 1).
Status of every item: **D** = decided by the owner, **P** = proposal (mine), **M** = to be decided by measurement.

---

## 0. Decisions this step is built on

| # | Item | Value | Status |
|---|---|---|---|
| 1 | Development | Google Antigravity on a **Windows PC**. The Pi gets plain Python, cron ~~and the agent~~ (no agent, D1). (Structure B) | D |
| 2 | ~~Agent runtime on the Pi~~ | ~~**Antigravity SDK** (`google-antigravity`), behind an adapter so it can be swapped~~ — no LLM agent (D1, D39); see the runbook | ~~D~~ |
| 3 | ~~SDK on Pi 4~~ | ~~Not confirmed.~~ The SDK ships a compiled runtime binary inside platform wheels; the ARM64 Antigravity binaries are reported to crash on CPUs below ARMv8.3 (Pi 4 = ARMv8.0). **Smoke test first (T0).** If it fails, the adapter uses the fallback backend | M |
| 4 | Height unit | Reported in **cm**, always labelled `estimate` (not a validated absolute value) | D |
| 5 | Camera focus | Set by hand **after the hardware is built**. Every focus change starts a new calibration (`calib_id`) | D |
| 6 | Pi RAM | ~~Unknown. Local fallback model size depends on it~~ 2 GB (D5) | ~~M~~ D |
| 7 | Lighting | ~~Both variants supported (`led.control`)~~ relay on/off (D32) | D |
| 8 | Analysis host | ~~Not decided.~~ The Windows PC (D2). Code must run on Pi, PC or rented machine unchanged | D |

---

## 1. Three roles

```
┌──────────────── Pi 4 (always on, must be complete alone) ────────────────┐
│ cron ─► main.py ─► capture ─► led_check ─► sensor ─► alert ─► upload/outbox│
│                    led_switch (relay only, GPIO17, fixed table)            │
│ telegram_bot.py   ~~agent.py, approval.py, proposals~~ (D1, removed)       │
└───────────────────────────────┬──────────────────────────────────────────┘
                                │ ~~photos + capture JSON (outbox, retry)~~ PC pulls over SSH (D3)
                                ▼
┌──────── Analysis host (Pi | Windows PC | rented VM — undecided) ─────────┐
│ homefarm_analysis/  "photos in, numbers out"                              │
│  calib → depth → height → grade      (rules, no model)                    │
│  color (gray card)                    (no model)                          │
│  detect (YOLO, truss)  segment (SAM)  (optional, from model registry)     │
└───────────────────────────────┬──────────────────────────────────────────┘
                                │ results JSON (numbers only)
                                ▼
                    ~~Pi: data/results/ ─► agent.py (summary, interpretation)~~ results stay on the PC
```

- Fixed jobs belong to cron + Python rules. ~~The agent only reads numbers and proposes.~~ No agent (D1).
- If the analysis host is missing, the Pi keeps capturing, logging, checking lamps and alerting; results simply stop arriving and the agent reports "no analysis since <date>".

---

## 2. Pi modules (`~/homefarm/`)

| File | Does | Input | Output | On failure |
|---|---|---|---|---|
| `config_loader.py` | Load + validate `config.json` (schema in step 2) | `config.json` | dict | Invalid config → keep last valid copy `config.last_good.json`, alert |
| `capture.py` | cam01, cam02 in turn; AF/AWB/AE off; by-path device | config | `data/images/camXX_YYYYMMDD_HHMM.jpg` | One camera missing → save the other, flag `cam_missing` |
| `led_check.py` | Brightness of gray card / frame in photo → lamp on/off | photo | `led_on`, `brightness` | Gray card not found → use frame mean, flag |
| `led_switch.py` | **Only if `led.control = relay`** (was `gpio_mosfet`, removed 2026-11-21). Sets relay IN1 (GPIO17) from a fixed on/off table in config; runs every minute from cron and at boot | config | relay state, log line | Error → alert; never retried by the agent |
| `sensor.py` | AHT20 upper (bus 1), lower (bus 3); HC-SR04+ water level (2026-11-21) | — | `data/logs/sensor.csv`, `water_level.csv` | `read_ok=0` row, keep going |
| `alert.py` | Threshold rules, lamp mismatch, camera/sensor failures, disk space | logs, flags | `data/alerts/*.json` + Telegram | Telegram down → stays in queue |
| ~~`upload.py`~~ | ~~Send capture JSON + photos to analysis host~~ (deferred, D3: the PC pulls) | | | |
| `results_inbox.py` | Receive results JSON from analysis host | results | `data/results/` | Missing → "no analysis" status |
| `main.py` | Order: capture → led_check → sensor → alert ~~→ upload~~; `--sensor-only` | — | capture JSON | Each step wrapped; one failure does not stop the rest |
| ~~`agent.py`, `llm_client.py`, `approval.py`~~ | ~~LLM agent~~ — moved to `deferred/` (D1) | | | |
| `telegram_bot.py` | Alerts out, questions in, approve/reject buttons | — | — | Down → alerts queue |

### Process and permission boundaries (P)

| Process | Linux user | Can read | Can write | GPIO |
|---|---|---|---|---|
| cron jobs, `approval.py`, `led_switch.py` | `homefarm` | all | `data/`, `config.json` | yes |
| `agent.py` + `llm_client.py` | `hfagent` (separate) | `data/logs`, `data/results`, summaries | `proposals/` only | **no** (not in `gpio` group) |
| `telegram_bot.py` | `homefarm` | — | queue | no |

- Secrets: `.env.bot` (bot token, user `homefarm`), `.env.llm` (LLM key, user `hfagent`). Mode 600. Never logged, never uploaded.
- This makes "the agent never touches config, lamps or secrets" a file-permission rule, not only a prompt rule.

---

## 3. Analysis package (`homefarm_analysis/`)

One command, same on every host:

```
python -m homefarm_analysis.run --capture <capture.json> --images <dir> --config <config.json> --out <results.json>
```

| Module | Does | Needs a model | Default host (M) |
|---|---|---|---|
| `calib.py` | Stereo ChArUco calibration → `calib/<calib_id>.json` (reuse T-Prox ChArUco code) | no | PC (once per focus/plate change) |
| `depth.py` | Rectify, disparity, depth; % empty pixels | no | measure on Pi 4 first |
| `height.py` | Rail plane from rail marker **every capture**; plant pixels (≥1 cm and green); top-5 % per zone; **overlap zone only** → `height_cm_estimate`; single-camera zones → `relative` only | no | same as depth |
| `grade.py` | d = bar height − plant top; grade A–E; 3-day rule (E immediate); zone diff ≥5 cm rule; discard if empty >50 % | no | same as depth |
| `color.py` | Gray card normalisation, specular removal, indices; upper/lower leaves via height | no (SAM masks optional) | anywhere |
| `detect.py` | **Single call point** for the detector (YOLO11 now, replaceable); truss → `visible_trusses`, `first_seen` | yes | measure on Pi 4 |
| `segment.py` | SAM 2.1 masks; tomato weights only for tomato pots; stock SAM for lettuce/foliage | yes | server |
| `model_registry.py` | Load models listed in config; check file hash; missing → step status `skipped_no_model` | — | — |

Rules:
- Every result carries `model_versions`, `calib_id`, `config_hash`, `host`.
- A model or calibration change starts a new comparison series; no direct comparison across it.
- Steps are independent: depth failure does not stop color; model failure does not stop height/grade.

---

## 4. Behaviour on failure

| Situation | Behaviour |
|---|---|
| No internet | Capture, sensors, lamp switch/check, alerts (local log) continue; outbox grows; agent uses `ollama` or `rules` |
| No analysis host | Same as above; agent reports days without analysis |
| Antigravity SDK fails on Pi | `llm_client` skips it permanently (`agent.backend_order` in config) |
| Model file missing / hash mismatch | That step skipped, status recorded; others run |
| Agent crash | No effect on cron jobs; `alert.py` notes "agent silent > 24 h" |
| Camera missing | Other camera saved; height/grade skipped that capture |
| Power cut (relay) | GPIO17 is an input at boot → relay state depends on the module (`active_low`) until `led_switch.py` runs at boot; check on the Pi (docs/wiring.md) |
| SD card filling | Alert at a threshold (value in config, step 2); originals are not deleted automatically |

---

## 5. Pre-build test before any module

~~**T0 — Antigravity SDK on Pi 4** (decides `agent.backend_order`):~~ obsolete (D1). The step-1
pre-build checks are `python -m pi.hw_check` (`docs/pi_setup_hw.md`) and the runbook.
1. `pip install google-antigravity` in a venv on the Pi (is there an aarch64 wheel?).
2. Run the SDK hello-world with a Gemini API key from `.env.llm`.
3. Pass = a reply is printed. Fail = install error, `Illegal instruction`, or crash → use `gemini_http` as first backend.

---

## 6. Still open (affects step 2+)

| Item | Who decides |
|---|---|
| Pi RAM → local model size | owner checks `free -h` |
| T0 result | measurement |
| ~~Analysis host~~ | ~~owner (comparison table to follow)~~ the PC (D2) |
| ~~Lighting variant,~~ lamp hours | owner (relay, D32; `led.schedule` still null) |
| Results return path (host → Pi) | follows host choice |
