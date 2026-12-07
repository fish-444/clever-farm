---
trigger: model_decision
description: "Apply whenever running the camera calibration (the calibrate-cameras workflow or any calib.* or scan.* tool) in this workspace."
---

# Camera calibration rules (short, 2026-11-22)

`AGENTS.md` still applies. Running the tools is optional for an agent; the owner can run them.

1. Run `python -m calib.next --config config/config.json`, then exactly the `next_cmd` it names
   (venv Python: `& "$env:LOCALAPPDATA\venvs\homefarm\Scripts\python.exe" -m ...`).
2. Read only the one JSON line a tool prints. Never open, read or describe images.
3. On a failure: show the owner `todo_ko` (and `error`) in short Korean, retry once after the
   owner says done, then stop.
4. Never edit code, tests, docs, config or anything in `calib/`. Never change a threshold. Config
   changes come only from tools, after the owner clearly approves (`--confirm`).
5. After each tool run append ONE line to `logs/antigravity_LOG.md`:
   `YYYY-MM-DD HH:MM | <step> | <tool> | exit <code> | <todo_ko or error, one line>`.
6. Never run `ssh`, `scp` or `sudo` yourself. A `sudo` command is shown to the owner to run.
7. The tools write on the Pi only `/home/gusdn/homefarm/calib_capture.py` and under
   `/home/gusdn/homefarm/data/calib/`; nothing is ever deleted there (AGENTS rule 3).
8. Never fill a null hardware value (`motion.*`, `rig.*`, `bed_markers.*`, `led_tilt.*`,
   `photometric.*`, `color_ref.*`): tell the owner the key from `missing_keys`, then stop.
9. Bars tilt only through the interlock (only while parked; the bridge never moves while a bar is
   tilted). Never work around a refusal.
10. Gate limits are starting values (`_validated: false`): a pass is "within the starting limits".
    Rail, flat-field and colour have no gate: report the numbers, never call them good or bad.
11. The step-block criterion (`step_block.max_abs_error_cm`) may change only before its first run.
12. Field of view and baseline from the tools are `measured`; the 70 deg diagonal and
    `camera_plate` were assumptions. Say so when you show both.
