---
name: calibrate-cameras
description: Calibrate the homefarm bridge cameras step by step with calib.next and calib.run (eight steps) while the owner handles the board.
---

# Calibrate cameras (short, 2026-11-22)

Rules: `.agents/rules/calibration.md`. Guide for people: `docs/calibration.md`.

1. Run `python -m calib.next --config config/config.json`. Read its JSON line.
2. If `stage` is `done`: tell the owner "캘리브레이션 완료" and stop.
3. Tell the owner `todo_ko` in short Korean (one instruction). Wait until the owner says done.
4. Run the `next_cmd` exactly as given (add `--no-preview` to `calib.run`). Read its JSON line.
5. Exit 0: say the result in one Korean sentence. If the line has `activate_cmd`, ask the owner
   "활성화할까요?"; only on a clear yes run that command.
6. Exit not 0: show `todo_ko` (or `error`), wait for done, run the same command once more. If it
   fails again, stop and say which key or step needs the owner.
7. Append one line to `logs/antigravity_LOG.md` after every run, then go back to 1.

Pi-side steps (`photometric`, `intrinsics --rail-sweep`, `rail`, `color ...`) run on the Pi; if
`next_cmd` is one of them, give the owner the command to run there and wait for the JSON line.
