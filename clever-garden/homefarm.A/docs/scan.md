# Scan capture — guide

Written 2026-11-18 (D17), updated 2026-11-20 for the one-axis bridge (D18), park rule (D25),
capture loop (D24) and bundle adjustment (D28, D29). Manual commands; nothing is scheduled.
Tested with the simulated rig only. The bridge drive is an open-loop timed DC motor (D34,
2026-11-21): no limit switch, homing by a bounded drive, `cmd_x_mm` is a timed estimate and
the per-shot pose comes from the bed markers (`scan.poses`). The camera control calls are not
written, so `scan.run` and `scan.loop` refuse on real hardware for now.

## Needs

- Active stereo calibration (`calibration.current_id`) and active rail calibration
  (`calibration.rail_current_id`), made with that stereo calibration.
- `motion.x_travel_mm` and `motion.park_x_mm` set.
- Marker strips measured or surveyed (`docs/frames.md`).
- Camera geometry settings equal to `camera_lock` (`scan.run` refuses otherwise, naming the key).

## Commands

All print one JSON object; exit code 4 names any config key that is still null.

| Command | Where | Does |
|---|---|---|
| `python -m scan.plan --config config/config.json [--scan <id>]` | PC | Positions along the rail; `<scan root>/<id>/plan.csv`; y coverage of the two cameras |
| `python -m scan.run --config ... --scan <id> [--root <folder>]` | Pi (sim only for now) | Check the settings lock; home; lock exposure and white balance; per position: move, settle, cam01 then cam02 (sensor read only if `scan.carriage_sensor` is set); restore the cameras; park; `manifest.csv` |
| `python -m scan.loop --config ... --scan <id>` | Pi (sim only for now) | Beta positions, then alpha positions while a pot is not located (D24); park; `loop_log.csv`, `pots.json` |
| `python -m scan.poses --config ... --scan <id>` | PC | Start pose per image: rail model, then the joint marker pose of both cameras; occlusion summary; `poses.json`, `manifest_poses.csv` |
| `python -m scan.bundle_adjust --config ... --scan <id>` | PC | All poses of the scan together; marker plane (height zero); median / max marker error, alert above `scan.alert_px` |
| `python -m scan.export_colmap --config ... --scan <id>` | PC | `colmap/cameras.txt`, `images.txt`, empty `points3D.txt` |

Scan root: `scan.root` (default `C:/homefarm_data/scans`, outside OneDrive), or `--root`.

## Plan

- Footprint of one image on the plane `scan.plane_z_mm` (bed frame z; 0 = marker plane),
  seen from the lowest rig height the rail calibration measured, for the camera with the
  smaller view, through the middle of each image edge.
- Neighbouring positions along the rail overlap by at least `scan.overlap_target` (0.7,
  starting value, not validated). The JSON says when the travel cuts the plan short
  (`travel_clipped`) and how much of the bed ends is not seen (`uncovered_mm`). There is no y
  axis: `y_coverage` / `y_uncovered_mm` give the bed strips across y that the two cameras
  together see or miss.
- Planning for a plane above the bed (for example the plant tops) gives a smaller footprint
  and more positions.

## manifest.csv

`scan_id, pos_idx, cmd_x_mm, cam_id, file, sha256, timestamp, clock_synced, exposure,
wb, temp_c, rh_pct, pose_source, pose_reproj_px` — one row per image.

- `clock_synced`: 1 / 0 from `pi.clock.clock_synced` (`timedatectl`; was `yes`/`no`/`unknown`
  before 2026-11-22). The Pi has no RTC (on hold);
  after a reboot without network the timestamps can be wrong.
- `exposure`, `wb`: the values locked at the start (the automatic values at that moment).
- `pose_source`, `pose_reproj_px`: empty in `manifest.csv` (written on the Pi, never changed);
  filled in `manifest_poses.csv` by `scan.poses`: `pnp` (markers), `rail_model` or `none`;
  `scan.bundle_adjust` sets `ba` in `poses.json`.
- `temp_c`, `rh_pct`: one reading of the carriage sensor per position (only when
  `scan.carriage_sensor` is set: `aht_upper` since 2026-11-21, D20 settled by D31), written on both rows. **It mixes time and position**: the carriage moves through the box while the
  air changes, so a difference between positions is not a spatial gradient by itself. It may
  also read high if it sits near the motor driver (L9110S).

## Poses and COLMAP

- `poses.json`: per image `R`, `t_mm`, `centre_mm`, `pose_source`; convention
  `X_cam = R @ X_bed + t`.
- **Poses are in mm in the bed frame**, not in metres and not normalised. Most 3DGS / 2DGS
  loaders accept any unit, but scene-scale settings (near/far, densification thresholds) may
  assume a scene of a few units; scale them or the poses before training.
- `cameras.txt` uses the `OPENCV` model (or `FULL_OPENCV` when the calibration has a k3 term).
  2DGS expects undistorted `PINHOLE` cameras: run `colmap image_undistorter` with
  `--input_path <scan>/colmap --image_path <scan>/images` first.
- Image names in `images.txt` are relative to `<scan>/images/` (`cam01/000.jpg`).
- `points3D.txt` is empty: poses are known, no points are triangulated here.
