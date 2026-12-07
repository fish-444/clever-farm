# Decisions

Newest first. Each entry: what the owner decided, and what changed in the repo because of it.

## step 1 (2026-11-21) — D38–D45 (owner, prompt pack 01)

From `CLI_PROMPT_HOMEFARM_A_STEP1_01_SCAFFOLD_CONFIG_DECISIONS_2026-11-21.md` (rev 3). Step 1 =
calibration, data acquisition and preprocessing before any cultivation; plant growth, α adaptive
capture, LED-angle optimisation, alerts, dashboards and YOLO/SAM on real plants are out of scope.
Purpose of the step-1 outputs: once plants grow, image data for approximate plant size (height,
projected area, width) and RGB colour, comparable across days. `decided` = stated as an
owner-confirmed fixed fact of the pack; `proposed` = asked for by the pack, waiting for the
owner's yes. Owner answers of 2026-11-22: D41, D42 decided (2026-11-22); D44, D45 decided
(2026-11-21); D40 supersedes the photometric part of D26; D13 stays open. Run order and commands: `docs/step1_runbook.md`.

| # | Status | Decision |
|---|---|---|
| D38 | decided | **β plan only in step 1.** Fixed positions (`capture_loop.beta_positions_x_mm`, D24 beta); α stays in the code but off (`capture_loop.alpha_enabled` false) |
| — | decided | **Height zero = the fitted marker plane of each scan**: already D29, unchanged. z = 0 is the cultivation surface (pot-rail plane), where the strips lie (D27) |
| D39 | decided | **Calibration runs as command-line tools** the owner runs (`python -m calib.<tool> --config config/config.json`), one JSON line each, details in log files. An agent (Antigravity, D12) is optional, never edits code or thresholds, never receives images. Activation still needs the owner (`calibration.auto_activate` false, `--confirm`) |
| D40 | decided | **Colour comparability:** fixed photometric values per camera from config (`photometric`), a colour reference in every scan (`color_ref`), flat-field correction (`flat_field`), colour calibration (`color_calib`), LED-only light during capture (`ambient`). Supersedes the photometric part of D26 (owner 2026-11-22): once a `photometric.<cam>` value is filled, `calib.check_lock` enforces it (a difference is refused, exit code 4, event `photometric_mismatch`); while it is null it is only logged |
| D41 | decided (owner, 2026-11-22) | **Step-1 outputs per scan:** a colour-corrected top-view mosaic and a height map on one bed grid (`mosaic.cell_mm`, `mosaic.blend`) |
| D42 | decided (owner, 2026-11-22) | **Day-to-day comparison on the grid only**, never raw images at the same commanded x: the timed DC rail (D34) does not stop at the same place twice. Acceptance values in `step1` |
| D43 | decided | **Camera long side along y.** The 1280 px side runs along bed y (`camera_lock.<cam>.orientation = long_side_along_y`); height stays 720 until prompt 02 reports whether 1280 x 800 MJPG is offered; the owner switches, never the code |
| D44 | decided (owner, 2026-11-21) | **Calibration board placed by hand on wedge stands**, no motorised tilt stand (`calibration.rail_sweep`: `wedge_deg` to measure, placement list the owner may edit) |
| D45 | decided (owner, 2026-11-21) | **Depth:** along-rail pairs (same camera, `depth.pair_spacings_mm` 20/30/45 mm) are the main source; cross-lane pairs (cam01-cam02) are searched only near the along-rail answer (`depth.cross_lane_search_px`); the two are fused, a cell where they disagree by more than `depth.max_source_disagreement_mm` is flagged |

### Consequences

- Config (merged, owner values kept): `camera_lock.<cam>.orientation`, `rig.cam_y_mm` (cam01 100,
  cam02 200, decided), `rig.lens_height_above_z0_mm`, `photometric`, `color_ref`, `flat_field`,
  `color_calib`, `ambient`, `calibration.rail_sweep`, `calibration.auto_activate`, `depth`,
  `mosaic`, `step1`; `scan.carriage_sensor` = `aht_upper` (D20 settled by D31);
  `rail_calibration.pair_spacing_mm` adds 20 and 45. Unknowns are null; starting values
  `_validated: false`. `python -m pi.config_loader --merge-from config/config.example.json
  --write` adds missing keys to a config without touching owner values.
- `docs/step1_runbook.md` (Korean): run order, commands, hand work.

### Open (conflicts are listed, not edited)

- **D13 capture times stay open:** config `capture.times` 12:00/15:00/18:00/21:00 (D13) vs
  09:30/17:30 also stated. Tools read config and never change it.
- ~~D26 says photometric settings are "logged only"; D40 fixes them from config; open.~~ Settled by
  the owner 2026-11-22: D40 supersedes the photometric part of D26 (see D40, D26).
- D17 put daily scheduled capture on hold; step 1 captures are scans (D38). Whether the cron
  capture (`pi/main.py`) runs in step 1 is open.
- `camera_plate.offsets_cm` and `camera_plate.height_above_plant_top_cm` are the old layout
  (before D18); `rig.cam_y_mm` and `rig.lens_height_above_z0_mm` replace them for step 1.
- `led.bars.position` (`front_back`) and `led.bars.tilt_deg` (30) predate D18/D21.
- D19 says the cross-lane baseline is "about `rig.camera_gap_spacing_mm`"; `rig.cam_y_mm` gives
  100 mm nominal; the calibration measures the real value.

## 2026-11-21 — D31–D37 (owner)

From `CLI_PROMPT_HOMEFARM_A_B_HW_DRIVERS_CONFIRMED_WIRING_2026-11-21.md` §1 and the wiring
drawing `docs/wiring_step1_2026-11-21.png` (`홈팜A_배선도_전선단위_step1_확정.png`). Status of all:
`decided` (values the drawing does not give are `to_measure`).

| # | Decision |
|---|---|
| D31 | **Step-1 pins (BCM).** Relay CFR-02 IN1 GPIO17, IN2 GPIO27 (spare); servo LED 1 GPIO18 (PWM0), servo LED 3 GPIO19 (PWM1); L9110S A-IA GPIO22, A-IB GPIO16; HC-SR04+ TRIG GPIO5, ECHO GPIO6; AHT20 upper on I2C1 (pins 1/3/5/6, on the bridge, 4-wire cable through the cable chain), AHT20 lower on I2C3 (i2c-gpio, GPIO23 SDA, GPIO24 SCL, fixed 170-pin breadboard); breadboard power pin 17 (3.3 V) and 14 (GND); common ground pin 9; cameras on the two black USB 2.0 ports |
| D32 | **Lamp: relay, on/off only.** All three LED bars in parallel on relay COM1/NO1 (12 V). No dimming. `gpio_mosfet` removed. Supersedes the open "lighting variant" (structure doc §0 item 7) |
| D33 | **No RTC** (DS3231 on hold). The clock comes from NTP; every log row keeps `clock_synced`. Scheduled capture is skipped with reason `clock_not_synced` while not synced (`clock.require_sync_for_capture`, starting value true); sensor rows are still written with `clock_synced = 0` |
| D34 | **Rail: open-loop timed DC drive.** One of the owner's 3 V small DC motors on an L9110S, powered from 5 V (duty cap `max_duty` 0.6 = 3/5, starting value). No encoder, **no limit switches**. Homing = drive toward the home end for a bounded time, then x = 0; later positions are timed estimates; the true per-shot pose comes from the bed markers. Every move has a timeout |
| D35 | **LED tilt actuator: 2 x MG90S servos** on the 5 V servo bus, driven by the Pi's hardware PWM (no PCA9685: removed). Commanded angle, no feedback |
| D36 | **Water level: HC-SR04+ ultrasonic** at 3.3 V, fixed at cultivation-surface height, looking down at the solution (no stilling tube, not rail-mounted). Speed of sound from the `aht_lower` temperature |
| D37 | **Power (proposed, as drawn; documentation only).** 12 V 5 A adapter, DC lead cut and split with 5-way lever connectors; XL4015 #1 at 5.0 V for servos, L9110S VCC, relay VCC; XL4015 #2 at 5.1 V for the Pi (USB-C lead); MP1584EN 5 V spare; all grounds common. **No fuse, no power switch, no E-stop**; the Pi is always on |

### Consequences

- D31: config `led.relay`, `led_tilt.servo`, `motion.dc`, `water_level.ultrasonic`; pin check in
  `pi/config_loader.py` (via `pi/hw/pins.py`): no GPIO twice, none on I2C1 (2, 3) or the I2C3
  pins, the servos on two different hardware PWM channels. AGENTS.md rule 4 lists the pins.
  `docs/wiring.md` (Korean), `docs/pi_setup_hw.md` (Korean; overlays, packages, checks).
- D32: `RelayLamp` (pi/hw/real.py), `make_lamp` (pi/hw/motion.py), `pi/led_switch.py`
  `apply_schedule`; `led.control` enum `builtin_timer | relay`; `led.gpio_pin` moved to
  `led._obsolete`; `GpioLamp` removed. `active_low` to measure (`pi.hw_check relay`).
- D33: `pi/clock.py` (`timedatectl` NTP state); `sensor.csv` gets `clock_synced` and `reason`
  columns; `pi/main.py` skips capture with `clock_not_synced`; config `rtc`, `clock`.
- D34: `pi/hw/dc_rail.py` `DcRailDriver` (replaces the `StepperDriver` stub): duty clamped to
  `max_duty`, run time |dx| / `speed_mm_s[dir]`, watchdog at run time x `move_timeout_factor`,
  `stop()` in `finally`, every drive logged to `data/logs/motion.csv`; `MotionDriver.estimated`.
  `motion.driver` enum `sim | dc_timed` (`stepper` removed; unknown -> ConfigError);
  `motion.home_end` = `"a" | "b"` (the L9110S input that runs there); `steps_per_mm_x`,
  `max_speed_mm_s` moved to `motion._obsolete`; `limit_switches: null`.
- D35: `ServoTiltDriver` (pi/hw/led_tilt.py, replaces `RealLedTiltDriver`): kernel PWM through
  sysfs, 50 Hz (RC-servo convention), linear angle -> pulse, clamped, refuses null mapping, limits
  or move time; `release()`. `led_tilt.driver` adds `servo_hwpwm`. Interlock (D25) unchanged.
- D36: `UltrasonicSensor` implemented (lgpio alert callbacks, 10 µs trigger, echo timeout);
  `TofSensor` and `sensor_type: tof` removed; a failed ping is an invalid sample with a reason;
  `water_level.csv` gets `temp_c_used`.
- D37: config `power` block (documentation only), `fuse/power_switch/estop: false`.
- `pi/hw_check.py`: owner bench checks (`pins`, `relay`, `servo`, `rail`, `ultrasonic`, `aht`,
  `all`), one JSON line, never writes config.

### Left open by these decisions

- To measure, in hardware-test order: `led.relay.active_low`; `led_tilt.servo.pulse_us_at_*`,
  `angle_min_deg`, `angle_max_deg`, `home_deg`, `servo.move_time_s`; `motion.home_end`,
  `dc.duty`, `dc.home_drive_s`, `dc.speed_mm_s`, `x_travel_mm`, `park_x_mm`;
  `water_level.mount_height_mm`, `min_range_mm`, `ultrasonic.echo_timeout_ms`.
- Whether the relay holds its state after `pi.led_switch` exits (the GPIO line is released when
  the process ends); check once on the Pi, else run the switch as a service.
- Homing drives into the rail end for `home_drive_s` with no switch: the motor stalls there for
  the rest of that time (stall current through the L9110S). Keep `home_drive_s` short.
- `pi/capture.py` (camera grabbing) stays a TODO for the step-1 pack.
- Conflicts not changed (reported): `capture.times` 12:00/15:00/18:00/21:00 (D13) vs 09:30/17:30
  in the 11-21 pack; `camera_plate.offsets_cm` is the old layout; `led.bars.position`
  `front_back` and `led.bars.tilt_deg` 30 predate D18/D21.

## 2026-11-19 / 2026-11-20 — D18–D30 (owner)

From two owner addenda: `CLI_ADDENDUM_HOMEFARM_A_ONE_AXIS_BRIDGE_LED_TILT_WATER_LEVEL_PHONE_MODE_2026-11-19.md`
(11-19) and `CLI_ADDENDUM_HOMEFARM_A_CALIBRATION_MARKER_STRIPS_BUNDLE_ADJUST_STEP_BLOCK_2026-11-20.md`
(11-20). The addenda use their own numbers, which collide with numbers already used here
(D13 = capture times, D14–D17 = the 11-18 prompt's D13–D16 shifted by one). They are recorded
as D18–D30; the column "addendum" gives the addendum's own label, so later prompts can be
mapped. The 11-19 note "mark the old D13 as superseded" means the gantry decision, which is D14
here; D13 (capture times) is unchanged. Status of all: `decided`.

| # | Addendum | Decision |
|---|---|---|
| D18 | 11-19 D13r | **One-axis bridge gantry.** Top frame about 50 x 30 cm with LED bars 1 (one edge), 2 (centre), 3 (other edge) along x. One bridge plate spans y above the LED plane and moves along x on one rail axis. cam01 hangs between LED 1 and 2, cam02 between LED 2 and 3. No y axis. Supersedes D14 |
| D19 | 11-19 D14r | **Cameras parallel, looking down.** The cross-lane stereo baseline is along y, fixed by the gap spacing (`rig.camera_gap_spacing_mm`, to measure). Moving the bridge along x gives a second, variable baseline: the same camera at two x positions. Supersedes D15 |
| D20 | 11-19 D16r | **Pi location.** The Pi sits in a fixed corner box; only the two camera USB cables (and any carriage sensor) run through the cable chain. AHT20 placement: undecided (`scan.carriage_sensor` null). Supersedes the "Pi rides on the carriage" part of D14 |
| D21 | 11-19 D17 | **LED tilt.** LED 1 and 3 are tilted by motors the Pi controls; LED 2 is fixed. ~~Motor type undecided~~ ~~superseded by D35 (2026-11-21)~~: MG90S servos on Pi hardware PWM |
| D22 | 11-19 D18 | ~~superseded by D36 (2026-11-21)~~ **Water level.** A downward distance sensor measures the water surface inside a stilling tube where there are no plants. Sensor type undecided (ToF or ultrasonic). Now: HC-SR04+ ultrasonic fixed at the cultivation surface, no stilling tube |
| D23 | 11-19 D19 | **Camera-free mode.** With no rig cameras the user takes at most 3 phone photos; pot positions come from those photos and the bed markers |
| D24 | 11-19 D20 | **Rule-based capture loop** (no LLM, D1). Beta first: fixed positions. Alpha only if needed: add positions until the stop rule is met |
| D25 | 11-19 D21 | **Park rule.** When not capturing, the bridge is parked at a rail end (`motion.park_x_mm`). Every capture routine ends there, also after errors |
| D26 | 11-20 §1 | **Settings lock.** Geometry settings (width, height, fourcc, focus) are locked in `camera_lock`; a difference refuses calibration and scans and makes the calibrations made with the lock stale. ~~Photometric settings (exposure, white balance, gain) are logged only~~ ~~superseded by D40 (2026-11-22)~~: logged while `photometric.<cam>` is null, enforced by `calib.check_lock` once it is filled |
| D27 | 11-20 D15r | **Bed marker strips.** Two strips of ArUco markers along both long (x) bed edges, outside the pot rows, at pot-rail height (z = 0), spacing about 8–10 cm (90 mm nominal). cam01 sees the front strip, cam02 the back strip. Supersedes D16 (corner markers) |
| D28 | 11-20 D24 | **Per-shot pose.** Rail-model poses are starting values; final poses come from marker PnP (both cameras together) plus a bundle adjustment per scan |
| D29 | 11-20 D25 | **Height zero from markers.** Height above the rail = distance above the marker plane fitted in the same scan |
| D30 | 11-20 gate change | **Intrinsics accept value:** held-out RMS ≤ 0.8 px ("good" ≤ 0.5 px), was train RMS ≤ 0.5 px (D12 tooling, 2026-11-17). Starting values |

### Consequences

- D18/D19: `motion` has x only (`y_travel_mm`, `steps_per_mm_y` removed; the schema refuses them);
  `MotionDriver.move_to(x_mm)`, `position() -> x_mm`; `SimDriver` errors depend on x only (sag,
  sideways drift, yaw/roll/pitch, backlash, play). Rail calibration: a 1-D list of positions
  every `rail_calibration.step_mm`, each reached from both directions; 1-D residual and rotation
  tables; report of z (sag), y drift, roll/pitch/yaw, repeatability, direction difference, and a
  predicted along-rail pair error table. `scan.plan`: 1-D positions; y coverage of the two
  cameras reported. Stereo code had no hard-coded baseline direction (rectification already
  picked horizontal or vertical); the test rig now has its baseline along bed y. New config
  block `rig` (gap spacing, bridge above LED, frame height; all to measure).
- D20: `scan.run` reads a sensor only when `scan.carriage_sensor` is set.
- D21: `pi/hw/led_tilt.py` (sim driver, ~~stub real driver~~ servo driver since D35), `pi/hw/interlock.py`: refuses an angle
  outside the limits, refuses to run while a limit is null, refuses to tilt unless parked
  (`tilt_requires_park`), refuses to move the bridge while a bar is off its home angle (unless
  `safe_while_moving_deg`); every bar move logged to `led_tilt.log_file`.
- D22: `pi/hw/water_level.py`: median of `samples`, invalid when the spread is above
  `max_spread_mm` or a reading is below `min_range_mm`; logged to `water_level.log_file` with the
  sensor CSV's `timestamp`, `clock_synced` columns. ~~Real drivers are stubs.~~ Ultrasonic driver since D36.
- D23: `phone/ingest.py`, `docs/phone_mode.md`. Focal length from EXIF (35 mm equivalent) or
  from the markers (homography; needs slanted photos).
- D24: `scan/loop.py`, `scan/pots.py` (`PotDetector` interface, placeholder dark-disc detector;
  no model trained). `scans/<scan_id>/loop_log.csv`, `pots.json`.
- D25: `motion.park_x_mm` (to measure); `calib.rail_capture`, `scan.run`, `scan.loop` park in a
  `finally` block.
- D26: `camera_lock`, `calib/lock.py` (compare, event log `calib/calib_events.jsonl`),
  `calib.check_lock`; `scan.run` and `calib.remote_capture` refuse a geometry difference
  (photometric: see D40, 2026-11-22, `calib.lock.photometric_diffs`);
  the Pi capture script reports fourcc, autofocus and the photometric values.
- D27: `bed_markers.strips`, `spacing_mm_nominal`, `positions_x_mm` (optional ruler values),
  `z_offset_mm`, `survey_id`; `calib.make_marker_strips` (replaces `calib.make_bed_markers`);
  `calib.survey_markers` (positions from a dedicated scan, scale from the ChArUco board,
  per-marker uncertainty, ruler values compared and flagged).
- D28: `calib/bundle.py` (small Levenberg-Marquardt with Huber weights, no scipy);
  joint rig pose of both cameras per shot (`bundle.rig_pose`) in `scan.poses` and the rail
  solve; `scan.bundle_adjust`; per-scan occlusion summary of the strip markers.
- D29: `scan.bundle_adjust` writes the fitted marker plane; `calib.step_block_check` measures
  heights from it; the pass criterion `step_block.max_abs_error_cm` is recorded in a ledger at
  the first run and may not change afterwards.
- D30: intrinsics solve holds out 20 % of the views (fixed seed), fits the 5-coefficient and the
  rational model and keeps the lower held-out RMS, reports coverage (4 x 4, heat map PNG), tilt
  and distance spread and the residual against image radius. Stereo uses the active intrinsics
  (`calibration.intrinsics_current_id`) fixed, needs `--mount-state mounted`, rejects a pair
  when the board moved between the two frames of cam01 (`gates.stereo.still_px`), and compares
  the baseline with `rig.camera_gap_spacing_mm`. `calib.verify` on an intrinsics session checks
  the active intrinsics after mounting.
- `calib.status` (no session) shows each stage `ok`, `stale` or `missing` with the reason;
  `calib.report_event` records refocus, knock, mounted, frame height change, strip moved.

### Left open by these decisions

- ~~Motor, driver, steps/mm,~~ home end, speed, travel, park position: `motion.*` null (motor and driver decided by D34).
- ~~LED tilt motor,~~ angle limits, home angle; ~~water level sensor type,~~ mount height, minimum range (D35, D36).
- AHT20 placement (D20).
- The pot detector (only a placeholder exists) and `capture_loop.beta_positions_x_mm`.
- Natural features in the bundle adjustment (`scan.bundle_adjust.use_features`): not built
  (needs feature matching and the plant mask).
- With only ruler or printed marker positions (no survey), the bundle adjustment can trade
  marker spacing for rig height (about 1.2 mm in the synthetic test with 1 mm marker weights);
  a marker survey first is recommended.
- A single camera sees one strip, nearly a row of markers: its own pose is weak across the
  strip (up to about 5 mm in the synthetic test). The joint pose of both cameras is used
  everywhere; a shot where only one camera sees markers is weaker.
- The post-mount check by reprojection RMS alone did not catch a 2 % focal change in the
  synthetic test; a focal re-estimate (`gates.intrinsics.verify_focal_rel`, 1 %) was added.
- Writing to the parent `홈팜/handoff/` folder from Antigravity: not decided; Antigravity logs to
  `logs/antigravity_LOG.md` in this repository.
- D13 (capture times) stays on hold under D17.

## 2026-11-18 — D14–D17 (owner)

The owner's prompt of 2026-11-18 numbered these D13–D16. D13 was already used on 2026-11-17
(capture times), so they are recorded as D14–D17. Status of all four: `decided`.

| # | Decision |
|---|---|
| D14 | ~~superseded by D18 and D20 (2026-11-19)~~ **Gantry rig.** cam01 and cam02 are fixed rigidly on one plate. The plate rides on a carriage that moves in x and y only (no z) on ball-bearing drawer slides driven by motors. The AHT20 sensor, the cameras and the Pi ride on the carriage. Motor type, driver, steps/mm, pins and limit switches are **not chosen yet** |
| D15 | ~~superseded by D19 (2026-11-19)~~ **Cameras parallel.** Both cameras look straight down, optical axes parallel, baseline along x (the long bed side). The stereo assumptions stay valid |
| D16 | ~~superseded by D27 (2026-11-20)~~ **Bed markers.** 3–4 ArUco markers fixed at the bed edges give the camera pose and the metric scale for each shot |
| D17 | **Scan capture.** After calibration, the rig takes multi-position scan sessions for 3D reconstruction and analysis data. Daily scheduled capture (`pi/capture.py`) is **on hold**; not implemented |

Risks to design around (from the slide type, not measured): sag when a slide is extended
(camera height changes with position), lateral play, and vibration after a move.

### Consequences

- Frames: `docs/frames.md` (bed, rig, motor). Scan guide: `docs/scan.md`.
- Config: new blocks `motion` (all hardware values null, `_status: undecided`), `bed_markers`
  (`_status: to_measure`, dictionary `DICT_5X5_50`; the ChArUco board uses `DICT_4X4_50`),
  `rail_calibration`, `scan`; `calibration.rail_current_id`. Every number added is a starting
  value (`_validated: false`). Tools refuse a step that needs a null value and name the key.
- Motion: `pi/hw/base.py` `MotionDriver` (waits `settle_s` after every move), `pi/hw/fake.py`
  `SimDriver` (injected sag and play), `pi/hw/real.py` `StepperDriver` (stub, raises
  `NotImplementedError`; ~~superseded by D34 (2026-11-21)~~: removed, `pi/hw/dc_rail.py`), `pi/hw/motion.py`, `pi/hw/sim_rig.py` (rendered fake frames).
- Calibration: new mode `rail` (`calib.rail_capture`, `calib.solve --mode rail`, `calib.verify`,
  `calib.activate`), `calib.make_bed_markers`, `calib.pose_from_markers`. The rail step reports
  residuals only; it has no pass/fail gate. Activating a rail result sets
  `calibration.rail_current_id`; `calibration.current_id` stays the stereo result.
- Scan: package `scan/` (`plan`, `run`, `poses`, `export_colmap`). Manual commands only;
  `scan.run` runs only with the simulated rig until the hardware is chosen.
- D17 puts D13 on hold: `capture.times`, `transfer.pull_times` and `pi/cron/crontab.example`
  are kept as they are, nothing is scheduled.
- AGENTS.md rule 9 ("no 3D reconstruction") is narrowed by D17: the repo prepares data for
  reconstruction (poses, COLMAP files); it still runs no reconstruction itself.

### Left open by these decisions

- Motor, driver, steps/mm, home corner, speed, travel: `motion.*` null.
- Which AHT20 rides on the carriage (`scan.carriage_sensor`) and whether the second one stays.
- How the Pi gets the rail and scan code and how the PC pulls scan folders (D3 only covers
  `data/images`).
- Gate for the rail residuals: set by the owner after the first real run.
- With only two markers in view the marker pose is weak (1–4 mm in the synthetic tests, against
  0.1–0.3 mm with three or more). Whether to raise `bed_markers.min_visible_for_pose` to 3 or to
  add markers is the owner's call.

## 2026-11-17 — D13 (owner)

| # | Decision |
|---|---|
| D13 | **Daily capture 4 times: 12:00, 15:00, 18:00, 21:00** (was 09:00, 17:00). Capture runs on the Pi by itself; a Wi-Fi drop must not stop it |

### Consequences

- Config `capture.times` = 12:00, 15:00, 18:00, 21:00; `transfer.pull_times` = 30 min after each
  (12:30, 15:30, 18:30, 21:30); `pi/cron/crontab.example` hours 12, 15, 18, 21.
- The Windows task `HomefarmPull` reads `transfer.pull_times`; it is not registered yet, so
  nothing to re-register.

### Left open by this decision

- The lamp must be on at every capture time, 21:00 included; `led.schedule` is still null.
- `pi/capture.py` is still a stub. When written: no network call in the capture path.
- The Pi 4 has no battery clock; after a reboot without Wi-Fi the time (and file names) can be
  wrong. ~~RTC module or a "clock not synced" flag: not decided.~~ ~~superseded by D33 (2026-11-21)~~: no RTC, `clock_synced` flag, capture skipped while not synced.
- SD card clean-up while the PC cannot pull: not decided (see D1–D5, left open).

## 2026-11-17 — D11–D12 (owner)

| # | Decision |
|---|---|
| D11 | Pi user is **`gusdn`** (was `farm`, D5). Home folder `/home/gusdn/homefarm` |
| D12 | **Camera calibration tool** (`calib/`) is built by Claude Code and operated on the real cameras through an Antigravity workflow. Two modes, because the frame and camera plate are not built yet: `intrinsics` now (one loose camera at a time), `stereo` after both cameras are bolted to the plate |

### Consequences

- D11: config `device.user`, `transfer.pi_user` = `gusdn`; `transfer.pi_data_dir` =
  `/home/gusdn/homefarm/data`.
- D12: config `calibration.*` (board, capture, camera paths, gates); package `calib/` (PC side),
  `pi/calib_capture.py` (Pi side); `.agents/rules/calibration.md`,
  `.agents/workflows/calibrate-cameras.md`; guide `docs/calibration.md`.
- D12 narrows the D3 rule "the PC never writes to the Pi": the calibration tools may write
  `/home/gusdn/homefarm/calib_capture.py` and files under `/home/gusdn/homefarm/data/calib/`,
  nothing else (enforced in `calib/remote.py`). The PC still never deletes on the Pi.
- The workflow operator is a development-time agent on the PC. D1 (no LLM agent on the Pi) is
  unchanged.
- All gate limits (`calibration.gates.*`) are starting values chosen before the first run;
  `gates._validated` is `false`.

### Left open by these decisions

- Camera paths exist twice in config: `calibration.cameras.<cam>.path` (written by
  `calib.find_cameras --set`) and `capture.cameras.<cam>.path` (daily capture, still null).
  Whether the second is filled from the first is not decided.
- `gates.min_sharpness`, `gates.drop_error_factor`, `advice.tilt_deg`, `preview_lines`,
  `board.page_mm/dpi/scale_bar_mm`, `capture.device_glob` and `pi_script_path` were not in the
  owner's table; they were added so that no number or path sits in code.
- `gates.stereo.min_pairs` counts solved plus held-out pairs (the owner's table does not say
  which).
- The numbering D6–D10 is not used in this file.

## 2026-11-16 — D1–D5 (owner)

| # | Decision |
|---|---|
| D1 | **No LLM agent.** Scope = (1) depth → height → grade, (2) YOLO truss detection, (3) SAM leaf analysis |
| D2 | **Analysis host = the owner's Windows PC.** |
| D3 | **The PC pulls photos from the Pi over SSH on a schedule.** No server, no upload endpoint |
| D4 | Temperature/humidity control (Mycodo) is **deferred** until D1 is done |
| D5 | Pi facts: hostname `cleverfarm`, user `farm`, Debian 13 trixie, Python 3.13.5, RAM 2 GB |

### Consequences

- D1: `pi/agent.py`, `pi/llm_client.py`, `pi/approval.py`, `.env.llm.example` moved to `deferred/`;
  `data/proposals/` removed; config `agent.*` and `alerts.agent_silent_hours` removed;
  `alerts.channel` is `"telegram"` or `null`.
- D2: config `analysis_host` (`data_root` = `C:/homefarm_data`, outside OneDrive).
- D3: config `upload.*` replaced by `transfer.*`; `pi/upload.py` moved to `deferred/`;
  new `pc/pull_photos.py` (SFTP, read-only on the Pi, SHA-256 checked, manifest).
  **The PC only reads from the Pi; it never writes or deletes there.**
  The SSH key has no passphrase so the scheduled task can run unattended; its path is only in the
  PC's local `config/config.json` (git-ignored).
- D5: config `device` block.

### Left open by these decisions

- Results return path (PC → Pi): none, because the PC never writes to the Pi. `pi/results_inbox.py`
  and `data/results/` are kept as stubs until the owner decides whether the Pi needs results at all.
- `data/outbox/` has no user now that `pi/upload.py` is deferred; kept until the Pi code is written.
- Python target: AGENTS.md says 3.11, the Pi has 3.13.5 (so does the PC). Not changed here.
- Old photos on the Pi are never deleted by the PC; SD card clean-up is not decided.
