# Camera calibration — operator guide

Built 2026-11-17 (D12), procedure v2 2026-11-20 (D18–D30). The tools were tested with synthetic
images, a simulated rig and a fake Pi only; they have not been run on the real cameras. All gate
limits are starting values (`_validated: false`). Claude Code builds the tools; Antigravity runs
them (`.agents/workflows/calibrate-cameras.md`). Prompt 05 (2026-11-22) added the one-command
layer, auto-capture, the rail sweep and colour: eight steps.

## One command per step (prompt 05)

- `python -m calib.next --config config/config.json` prints one JSON line
  `{stage, next_cmd, todo_ko, reason}`: what to run next. It changes nothing.
- `python -m calib.run <step> --config config/config.json [--cam camXX] [--manual|--rail-sweep]`
  chains new session → auto-capture → solve → verify and prints one JSON line with a Korean
  `todo_ko` (from the coverage cells, tilt and distance spread solve already reports). One
  automatic extra capture + re-solve, then it stops. Steps: `lock`, `photometric`, `intrinsics`,
  `stereo`, `rail`, `markers make|survey`, `step-block`, `color flat-field|reference|ambient`,
  `status`. Activation stays `calib.activate --confirm` (`calibration.auto_activate` false).
- Auto-capture (`calib.auto_capture`): keeps a view only when the board is still (two frames,
  `gates.still_px` 0.5 px), sharp, and new (a new coverage cell or a new tilt/distance bin). On the
  PC a preview window shows green = saved, red = skipped and the empty cells (`--no-preview` for
  agents). Over SSH one `calib_capture.py --burst` per view.
- State: the session folders only; an unfinished session of the same step is continued.

## Wedge stands (rail sweep)

Two hand-made stands, about 20° and 40°. Measure the real angle with a protractor into
`calibration.rail_sweep.wedge_deg`. `--rail-sweep --placement <name>`: the owner places the board
by hand (one of `calibration.rail_sweep.placements`: flat_center, tilt_+x, tilt_-x, tilt_front,
tilt_back, tilt_diagonal, flat_raised), the bridge sweeps the rail through the Interlock (bars at
home) and both cameras auto-capture. The rail moves the board along the image **short** axis (the
long side runs along bed y, D43): gaps along that axis are filled by the tool (extra stops). Only
what the rail cannot fix becomes a todo: more tilt, another tilt direction, or a gap along the long
axis (move the board toward the front or the back). Flat placements only → `degenerate_focal`.

## The eight steps

| Step | What | Command(s) | Owner by hand |
|---|---|---|---|
| 1 Settings lock | geometry settings match `camera_lock` | `check_lock --cam cam01`, `--cam cam02` | set and tape the focus if the lens has a ring |
| 2 Intrinsics | per camera K, distortion, measured FOV; may be done before the bridge exists | `calib.run intrinsics --cam camXX --manual` (or the single-pose tools: `new_session --mode intrinsics --mount-state unmounted`, `remote_capture`, `solve`, `activate`); after the rail is built `calib.run intrinsics --rail-sweep --placement <name>` | move the board slowly: corners, tilts 30–45°, distance ± 10 cm; the tool saves still views by itself |
| 2b After mounting | the intrinsics still hold | `report_event --event mounted`; `new_session --mode intrinsics --mount-state mounted`, about 5 views per camera, `verify` | hold the board in the middle band |
| 3 Cross-lane stereo | cam01 → cam02 on the bridge | `new_session --mode stereo --mount-state mounted`, `remote_capture --cams cam01,cam02`, `solve --mode stereo`, `verify`, `activate` | board in the middle band both cameras see; **hold it still** ("보드를 움직이지 마세요") |
| 4 Rail | bridge pose along the rail | `new_session --mode rail`, `rail_capture`, `solve --mode rail`, `verify`, `activate` | lay the board flat in view (optional); keep hands off the bridge |
| 5 Marker survey (once) | every marker's 3-D position | a dedicated scan with the board on the bed, then `survey_markers --scan <id> --square-mm <mm> [--confirm]` | stick the marker strips first |
| 6 Per-shot pose, height zero | per scan | `scan.poses`, `scan.bundle_adjust` | — |
| 7 Step block check | heights against a known block | `step_block_check --depth <npz> --placements <json>` (after prompt 07) | place the block: front lane, back lane, middle band, both rail ends |
| 8 Colour (D40) | fixed photometric values, flat-field, colour reference, ambient light | `calib.run photometric` → paste the snippet; `calib.run color flat-field` → `activate`; `calib.run color reference` → `activate`; `calib.run color ambient` | LED only; colour reference in its slot (printed with the marker strips); white or grey sheet over the bed for the flat-field; a light shield if `ambient` says "외부 빛 차단 필요" |

Rail (step 4) on the DC rail (D34): homing is the bounded drive (no limit switch); positions are
timed estimates, each still reached from both directions. The report adds the repeatability of
the timed stops (marker-measured against commanded, `timed_stops`) and writes
`motion.dc.speed_mm_s` candidates per direction (marker-measured distance / drive time) to
`logs/rail_speed_candidates.csv`; **never into config**. No gate.

## Hand-work order

1. Now: `calib.run lock`, `calib.run intrinsics --cam cam01 --manual` (then cam02), `calib.run markers make`
   (print, stick, measure; paste `color_ref_position_snippet`).
2. After the rail and the LEDs are built: `calib.run photometric` → `intrinsics --rail-sweep` (all
   placements you need) → `stereo` → `rail` → `markers survey --scan <id>` → `color flat-field` →
   `color reference` → `color ambient` → `step-block` (after prompt 07).
3. At any time: `calib.next` says what is next.

`calib.status` (no session) shows each stage `ok`, `stale` or `missing` with the reason.

## When to recalibrate

| Event (detected or entered) | Redo |
|---|---|
| a geometry setting differs from `camera_lock` (resolution, fourcc, focus) | intrinsics + cross-lane stereo |
| owner reports a refocus or a knock (`report_event --event refocus` / `knock`) | intrinsics + cross-lane stereo + rail |
| cameras mounted after an unmounted intrinsics run (`report_event --event mounted`) | `calib.verify` per camera |
| upper frame height changed (`rig.frame_height_cm` edited) | short rail check: `rail_calibration.check_positions` positions |
| marker strip moved or reprinted (`report_event --event strip_moved`) | marker survey |
| per-scan median marker reprojection error > `scan.alert_px` (1.0 px) | alert; suggests a rail check |

Photometric changes (exposure, white balance, gain) are logged while `photometric.<cam>` is null;
once filled they are enforced by `check_lock` (D40). A changed photometric value or
`lamp_state_for_capture` makes `color` stale; a missing flat-field too. **A focus change or any
move of a camera on the bridge invalidates the calibration.**

## Prepare

- Board: `make_board` → print at **100 %, no fit-to-page**, check the 100 mm bar, glue on a stiff
  flat backing, measure one square (mm). The tools refuse to solve without it.
- Marker strips: `make_marker_strips` → print at 100 %, join the sheets at the cut marks with the
  rulers continuing, stick both strips flat along the long bed edges outside the pot rows, "+y"
  arrow toward bed +y. Measure one marker side, and per strip its `y_mm` and the x of its first
  marker (`docs/frames.md`).
- Even light, no glare. Pi reachable (user `gusdn`, key only; IP when `.local` fails); OpenCV on
  the Pi (`sudo apt install -y python3-opencv`, owner runs it).

## Settings lock (step 1, D26)

`camera_lock.<cam>`: `width`, `height`, `fourcc`, `focus` (`fixed` when unknown,
`manual_taped` or `auto_disabled`). `check_lock` reads the camera on the Pi (read-only): a
geometry difference refuses with the key named and is written to `calib/calib_events.jsonl`;
photometric values are logged. `remote_capture` and `scan.run` refuse a geometry difference too.
Every calibration file stores the geometry it was made with.

## Intrinsics (step 2, D30)

- 20 % of the accepted views are held out (fixed seed, `gates.intrinsics.holdout_seed`). The
  5-coefficient and the rational distortion model are both fitted; the one with the lower
  held-out RMS is kept (`dist_model`).
- Report per camera: `rms_train_px`, `rms_heldout_px`, `good` (held-out ≤ 0.5 px), coverage on a
  4 x 4 grid (`coverage_<cam>.png` heat map, `empty_cells`), board tilt spread (target 30–45°),
  distance spread, residual against image radius, measured FOV.
- `mount_state` (`unmounted` / `mounted`) is recorded.
- Activate when both cameras are solved: sets `calibration.intrinsics_current_id`.
- After mounting: `verify` on a short intrinsics session (about 5 views per camera) with the
  active intrinsics: RMS above 1.5 x the held-out RMS, or the focal length re-estimated from those
  views more than 1 % off, marks the intrinsics stale. (In the synthetic test the RMS alone did
  not catch a 2 % focal change; the focal check did.)

## Cross-lane stereo (step 3)

- Needs `--mount-state mounted`. Intrinsics fixed from `intrinsics_current_id` (if set).
- Capture order per pose: cam01, cam02, cam01 again. If the board corners moved by more than
  `gates.stereo.still_px` (0.5 px) between the two cam01 frames, the pair is rejected and the
  JSON carries `warning: 보드를 움직이지 마세요`.
- Reports `baseline_cm` and `baseline_vs_ruler_mm` (against `rig.camera_gap_spacing_mm`; no gate).

## Rail (step 4)

- Positions every `rail_calibration.step_mm` (50 mm) over the full travel, `shots_per_position`
  (3) each, every position reached from −x and from +x (`approach_mm` away) to expose backlash.
  The bridge parks at the end (`motion.park_x_mm`), also after an error.
- With the timed DC drive (D34) there is no limit switch and no encoder: homing drives toward
  `motion.home_end` for `motion.dc.home_drive_s`, and every commanded x is a timed estimate.
  The rail report then shows how far the timed estimate is off (scale, repeatability,
  direction difference); scans use the marker pose per shot, not the commanded x.
- Pose per shot: the ChArUco board on the bed if cam01 sees it, otherwise the marker strips
  (both cameras together).
- `rail_report.csv` per position: `cmd_x_mm, meas_x/y/z_mm, z_dev_mm` (sag), `y_drift_mm`,
  `roll/pitch/yaw_deg`, `repeat_std_mm`, `dir_diff_x_mm` (backlash), residuals, `pose_source`.
- `pair_error`: predicted disparity (px) and depth (cm) error of an along-rail pair for spacings
  30–150 mm, from the measured repeatability: does the rail model alone suffice? No gate.

## Marker survey (step 5)

`survey_markers` adjusts a dedicated scan (many overlapping shots, board on the bed for scale):
rig poses, marker centres, marker side, board pose. The result is moved rigidly onto the printed
layout (bed frame); each marker gets an uncertainty. Ruler values are compared and flagged above
`bed_markers.survey_ruler_flag_mm` (2 mm). With `--confirm` it sets `bed_markers.survey_id`.

## Per-shot pose and height zero (step 6)

`scan.poses`: start = rail model; then one rig pose per position fitted to the markers both
cameras see. Occlusion summary: how many strip markers each image saw, the share below
`min_visible_for_pose`, the x range where that happened. `scan.bundle_adjust`: all rig poses of
the scan together, markers held near their positions (weights from the survey uncertainty, or
`scan.bundle_adjust.ruler_sigma_mm`), Huber loss, intrinsics fixed; positions without markers
are flagged and left out. Writes the fitted marker plane (height zero) and the median / max
marker error; above `scan.alert_px` it logs a `scan_alert`.

## Step block (step 7)

`step_block.max_abs_error_cm` (0.5 cm) is the pass criterion. It is declared **before** the
first run and stored in a ledger at that run; changing it afterwards is refused. Measure the
real step heights first (`step_block.heights_cm_measured`).

## Exit codes, files, judging

Exit codes: 0 ok, 1 gate failed / step failed, 2 Pi unreachable, 3 path missing on the Pi,
4 config, session or command-line error (null keys are named in `missing_keys`).
The Pi side writes only `/home/gusdn/homefarm/calib_capture.py` and JPGs under
`/home/gusdn/homefarm/data/calib/<session_id>/`; nothing is deleted there.
Image verdicts: `ok`, `no_board`, `blurred`, `too_few_corners` (see `calib/board.py`).
Result files: `calib/<calib_id>.json` with `mode`, `geometry`, `mount_state`, `cameras.<cam>`
(`K`, `dist`, `fov_deg` labelled `measured`, ...), `stereo` or rail tables, `gates`, `status`.
The 70° diagonal FOV and the plate offsets in `camera_plate` are assumptions from before building.
