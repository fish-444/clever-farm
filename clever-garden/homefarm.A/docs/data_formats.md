# Data formats

**Draft — finalised in step 3.** Examples only. All values below are made up.

## 1. Sensor log — `data/logs/sensor.csv`

```csv
timestamp,clock_synced,sensor_id,temp_c,rh_pct,read_ok,reason
2026-11-16T09:00:00+09:00,1,aht_upper,24.3,61.0,1,
2026-11-16T09:00:00+09:00,1,aht_lower,,,0,busy
```

`clock_synced` (2026-11-21, D33): 1 when NTP reports the clock synced, else 0 (no RTC).
`reason`: why `read_ok` is 0 (`busy`, `crc`, `i2c_error: ...`, `pc_sim: no sensor hardware`).
Water level: `data/logs/water_level.csv` (`timestamp, clock_synced, distance_mm, level_mm,
spread_mm, samples, valid, reason, temp_c_used`); rail moves: `data/logs/motion.csv`
(`timestamp, clock_synced, from_mm, to_mm, direction, duty, duration_s, result, reason`).

## 2. Capture JSON (Pi `data/captures/`, pulled by the PC)

Full example: `tests/fixtures/capture_example.json`.

```json
{
  "device_id": "homefarm-a",
  "timestamp": "2026-11-16T09:00:00+09:00",
  "images": [
    {"cam": "cam01", "file": "cam01_20261116_0900.jpg", "sha256": "<hex>"},
    {"cam": "cam02", "file": "cam02_20261116_0900.jpg", "sha256": "<hex>"}
  ],
  "sensors": {
    "aht_upper": {"temp_c": 24.3, "rh_pct": 61.0, "read_ok": true},
    "aht_lower": {"temp_c": null, "rh_pct": null, "read_ok": false}
  },
  "led_on": true,
  "brightness": 0.62,
  "led_control": "builtin_timer",
  "led_tilt_deg": 30,
  "heights": {"rail_height_cm": 12, "bar_height_above_rail_cm": null},
  "calib_id": null,
  "config_hash": "<sha256 hex of config.json>",
  "alerts": [],
  "flags": []
}
```

## 3. Results JSON (analysis host; return path to the Pi is open, see decisions.md)

```json
{
  "capture_ref": "capture_20261116_0900.json",
  "host": "analysis-pc",
  "calib_id": "calib_20261120_a",
  "model_versions": {"truss_detector": "v1"},
  "config_hash": "<sha256 hex of config.json>",
  "steps": {
    "depth": {"status": "ok", "empty_ratio": 0.12},
    "height": {
      "status": "ok",
      "zones": {
        "centre": {"height_cm_estimate": 14.5},
        "front": {"relative": 0.8},
        "back": {"relative": 1.1}
      }
    },
    "grade": {"status": "ok", "zones": {"centre": {"d_cm": 12.5, "grade": "D"}}},
    "color": {"status": "not_implemented"},
    "detect": {"status": "skipped_no_model"},
    "segment": {"status": "skipped_no_model"}
  }
}
```

- `height_cm_estimate`: overlap zone only. It is an estimate, not a validated value.
- `relative`: single-camera zones.
- Status values: `ok`, `skipped_no_model`, `discarded_empty_depth`, `failed`, `not_implemented`.

## 4. Pull manifest (PC, `<data_root>/raw/manifest.csv`)

Written by `pc/pull_photos.py`; one row per pull attempt of one file.

```csv
remote_path,local_path,bytes,sha256,pulled_at,status
/home/gusdn/homefarm/data/images/cam01_20261116_0900.jpg,C:/homefarm_data/raw/images/2026-11-16/cam01_20261116_0900.jpg,412345,<hex>,2026-11-16T09:30:04+09:00,ok
```

- Status values: `ok`, `hash_mismatch`, `download_failed`. Only `ok` rows stop a file from being pulled again.
- `logs/sensor.csv` is copied again whenever its hash on the Pi differs from the PC copy.
- The Pi folder `data/captures/` (capture JSON) is the path the puller reads; `pi/capture.py` must write there.
