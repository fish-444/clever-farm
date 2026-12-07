# Coordinate frames

Written 2026-11-18 (D14–D17), updated 2026-11-20 for the one-axis bridge (D18, D19), the marker
strips (D27) and the height zero (D29); 2026-11-21 for the timed DC rail (D34), the camera
long side along y (D43) and step 1 (`docs/step1_runbook.md`). Lengths in mm unless a key says `_cm`.

## Bed frame

- Origin: the bed corner nearest the start of the front marker strip (its first marker, the
  lowest id of `bed_markers.strips.front.ids`).
- x along the 50 cm side (the rail), y along the 30 cm side, z up (right-handed: seen from
  above, x points right and y points up).
- z = 0 is the cultivation surface (the pot-rail plane); the marker strips lie there (`strips.<s>.z_mm` = 0, plus
  `bed_markers.z_offset_mm` if they cannot sit exactly at rail height).
- Front strip: the long edge with the smaller y (cam01's side); back strip: the larger y (cam02).

## Bed markers (D27)

- Each strip is printed on joined A4 sheets by `calib.make_marker_strips`: markers every
  `spacing_mm_nominal`, an x ruler along the strip (0 = first marker centre), a 100 mm scale bar.
- Each marker lies flat, edges parallel to the bed axes, printed "+y" arrow toward bed +y.
- A marker's position is its centre. Where it comes from, best first: the marker survey
  (`bed_markers.survey_id`, x, y, z per marker with an uncertainty), a ruler value per marker
  (`positions_x_mm`), or the printed spacing: `x = strips.<s>.x_start_mm + k * spacing_mm_nominal`
  with the strip's `y_mm`.

How to measure (owner): one marker side (the black square, without the white border) into
`marker_mm_measured`; per strip, with a ruler from the origin corner: `y_mm` of the marker
centre line and `x_start_mm` of the first marker centre. Optional: each marker's x into
`positions_x_mm`. A survey (`calib.survey_markers`) replaces these; ruler values are then only
compared with it.

## Camera frames

OpenCV convention: x right in the image, y down, z forward (along the optical axis).
A pose is written `X_cam = R @ X_bed + t`; the camera centre in the bed frame is `-R.T @ t`.
Looking straight down with the image x along bed x, `R` is about `diag(1, -1, -1)`.
On this rig the image long side (x, 1280 px) runs along bed y (D43,
`camera_lock.<cam>.orientation`), so `R` is that matrix turned by 90° about the optical axis;
the sign of the turn is whatever the calibration finds (nothing in the code assumes it).

## Rig frame (D18, D19)

- Origin at the cam01 optical centre; axes of cam01. The bridge carries both cameras.
- cam02 follows from the active cross-lane stereo calibration: `X_cam02 = R @ X_cam01 + T`, with
  `R` and `T_cm` from `calib/<current_id>.json` (`T_cm` x 10 = mm). On the bridge the baseline
  runs across the bed (y), about `rig.camera_gap_spacing_mm`. Nominal lens centres (decided,
  2026-11-21): cam01 at y = 100 mm, cam02 at y = 200 mm (`rig.cam_y_mm`); lens height above
  z = 0: `rig.lens_height_above_z0_mm` (to measure).
- "Rig pose" anywhere in the code = the cam01 pose in the bed frame.
- Per shot, the rig pose is fitted to the markers both cameras see together
  (`calib.bundle.rig_pose`): each camera alone sees one strip, nearly a row of markers, which
  is weak across the strip. **The rig x of each shot comes from the markers (D28), not from
  the commanded x**: after timed homing the motor frame is only an estimate (D34).

## Motor frame

- Commanded `x_mm` after homing; 0 is the home position. There is no y axis (D18).
- Limits: `0..motion.x_travel_mm`. There is no limit switch and no encoder (D34): homing drives
  toward `motion.home_end` ("a" / "b" = the L9110S input that runs there) for
  `motion.dc.home_drive_s` and calls that x = 0. Every later x is a **timed estimate**
  (|dx| / `motion.dc.speed_mm_s`); the true per-shot pose comes from the bed markers.
  `home_end`, the drive time, the speeds and the park position (`motion.park_x_mm`, D25) are
  to measure.
- The rail need not be parallel to the bed x axis or have exactly 1 mm per commanded mm; the
  rail calibration measures both.

## Rail model (motor x -> rig pose)

`calib.solve --mode rail` fits, from the rig poses at positions every `rail_calibration.step_mm`
(each reached from -x and from +x):

1. line + scale: `centre = origin + axis * scale * x` (`axis`: unit vector in the bed frame);
2. residual table: what part 1 leaves at each position (sag, sideways drift), linear between
   positions, clamped outside;
3. rotation table: the bridge turn at each position against the mean rig rotation (roll,
   pitch, yaw about bed x, y, z), linear between positions:
   `R(x) = R_mean @ D(x).T`.

Stored in `calib/<calib_id>.json` (`"mode": "rail"`) with the stereo calibration it was made
with (`stereo_calib_id`) and `rig.frame_height_cm` at the time. A new stereo calibration or a
different frame height makes the rail result stale (`calib.status`).

## Height zero (D29)

Per scan, `scan.bundle_adjust` fits a plane to the refined marker centres (`marker_plane`:
`normal` pointing up, `d`). A height is `normal . p + d`: the distance above the marker plane of
the same scan, so a scale error acts on the plant height only, not on the full lens distance.

## Differences from older code and docs

- `camera_plate.offsets_cm` and `camera_plate.height_above_plant_top_cm` in config are
  assumptions from before the build (old layout); `rig.cam_y_mm` and
  `rig.lens_height_above_z0_mm` replace them for step 1, and the calibrations replace them for
  anything measured.
- The stereo result stores `T_cm` (cm); everything new uses mm.
- `bed_markers.ids` / `positions_mm` (corner markers, D16) are gone; see D27.
