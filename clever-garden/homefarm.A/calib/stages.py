"""When to recalibrate (11-20 addendum, step 7): each calibration stage is `ok`, `stale` or `missing`.

Stages: intrinsics (`calibration.intrinsics_current_id`), stereo (`calibration.current_id`,
cross-lane), rail (`calibration.rail_current_id`), marker survey (`bed_markers.survey_id`),
photometric (`photometric.<cam>` filled), flat_field (`flat_field.calib_id`), color
(`color_calib.calib_id`) (the last three: prompt 05, D40).
Sources: the active calibration files, the config and the event log (`calib.lock`).

| Event                                              | Redo                                   |
| geometry setting differs from camera_lock          | intrinsics + cross-lane stereo         |
| owner reports a refocus or a knock                 | intrinsics + cross-lane stereo + rail  |
| cameras mounted after an unmounted intrinsics run  | calib.verify per camera                |
| upper frame height changed (rig.frame_height_cm)   | short rail check: 3 positions          |
| marker strip moved or reprinted                    | marker survey                          |
| scan median marker error above scan.alert_px       | alert; suggest a rail check            |
| photometric values or lamp_state_for_capture changed | color (the result stores what it used) |
| a photometric difference refused by check_lock      | photometric (camera drifted or reset)  |
| flat_field.calib_id missing or changed              | color                                  |
| colour-patch drift above step1.max_color_drift      | alert (event color_drift_alert, prompt 07) |
A photometric change while `photometric.<cam>` is null is logged only (D40). No trigger depends on
limit switches or an RTC (there are none, D33, D34).
"""

import json
from datetime import datetime
from pathlib import Path

from calib import bed_markers
from calib import lock as lock_mod
from calib.common import REPO_ROOT


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _after(events: list[dict], kinds: tuple, created: str, cams: list[str] | None = None) -> list[dict]:
    when = _time(created)
    # same second counts as after: the log has one-second resolution, stale is the safe side
    return [e for e in events if e["event"] in kinds and _time(e["time"]) >= when
            and (cams is None or e.get("cam") in (None, *cams))]


def _load(calib_dir: Path | None, calib_id: str | None) -> dict | None:
    if not calib_id:
        return None
    path = (calib_dir or REPO_ROOT / "calib") / f"{calib_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _geometry_reasons(config: dict, result: dict) -> list[str]:
    stored = result.get("geometry") or {}
    reasons = []
    for cam, values in stored.items():
        for key, value in values.items():
            now = config["camera_lock"].get(cam, {}).get(key)
            if now != value:
                reasons.append(f"camera_lock.{cam}.{key} is {now}, the calibration was made with {value}")
    return reasons


def stage_report(config: dict, calib_dir: Path | None = None) -> dict:
    calibration = config["calibration"]
    events = lock_mod.read_events(calib_dir)
    report = {}

    def entry(name: str, calib_id: str | None, result: dict | None, reasons: list[str], redo: str) -> None:
        if calib_id is None:
            report[name] = {"status": "missing", "calib_id": None, "reasons": [f"{name} not activated"]}
        elif result is None:
            report[name] = {"status": "missing", "calib_id": calib_id, "reasons": ["calibration file not found"]}
        else:
            report[name] = {"status": "stale" if reasons else "ok", "calib_id": calib_id, "reasons": reasons,
                            **({"redo": redo} if reasons else {})}

    intr_id = calibration.get("intrinsics_current_id")
    intr = _load(calib_dir, intr_id)
    reasons = []
    if intr:
        reasons += _geometry_reasons(config, intr)
        reasons += [f"{e['event']} at {e['time']}" for e in _after(
            events, ("geometry_mismatch", "refocus", "knock"), intr["created"], list(intr["cameras"]))]
        reasons += [f"verify after mounting failed for {e.get('cam')} at {e['time']}"
                    for e in events if e["event"] == "intrinsics_verify_failed" and e.get("calib_id") == intr_id]
        if intr.get("mount_state") == "unmounted":
            mounted = _after(events, ("mounted",), intr["created"])
            verified = {e.get("cam") for e in events if e["event"] == "intrinsics_verified"
                        and e.get("calib_id") == intr_id}
            if mounted and not set(intr["cameras"]) <= verified:
                reasons.append("cameras mounted after an unmounted intrinsics run: run calib.verify per camera "
                               f"(verified so far: {sorted(verified)})")
    entry("intrinsics", intr_id, intr, reasons, "intrinsics + cross-lane stereo (or calib.verify after mounting)")

    stereo_id = calibration.get("current_id")
    stereo = _load(calib_dir, stereo_id)
    reasons = []
    if stereo:
        reasons += _geometry_reasons(config, stereo)
        reasons += [f"{e['event']} at {e['time']}" for e in _after(
            events, ("geometry_mismatch", "refocus", "knock"), stereo["created"])]
        source = stereo.get("stereo", {}).get("intrinsics_source")
        if intr_id and source not in (None, "solved_from_pairs") and source != intr_id:
            reasons.append(f"made with intrinsics {source}; the active intrinsics are {intr_id}")
        if report["intrinsics"]["status"] == "stale":
            reasons.append("the intrinsics are stale")
    entry("stereo", stereo_id, stereo, reasons, "cross-lane stereo")

    rail_id = calibration.get("rail_current_id")
    rail = _load(calib_dir, rail_id)
    reasons = []
    if rail:
        if stereo_id and rail.get("stereo_calib_id") != stereo_id:
            reasons.append(f"made with stereo {rail.get('stereo_calib_id')}; the active stereo is {stereo_id}")
        reasons += [f"{e['event']} at {e['time']}" for e in _after(events, ("refocus", "knock"), rail["created"])]
        frame_now = config["rig"]["frame_height_cm"]
        if rail.get("frame_height_cm") != frame_now:
            reasons.append(f"rig.frame_height_cm is {frame_now}, the rail calibration was made with "
                           f"{rail.get('frame_height_cm')}: short rail check, "
                           f"{config['rail_calibration']['check_positions']} positions")
        reasons += [f"{e['event']} at {e['time']}" for e in _after(events, ("frame_height_changed",), rail["created"])]
    entry("rail", rail_id, rail, reasons, "rail (short check after a frame height change)")

    survey_id = config["bed_markers"]["survey_id"]
    survey = None
    if survey_id:
        path = bed_markers.survey_path(survey_id, calib_dir)
        survey = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    reasons = []
    if survey:
        reasons += [f"{e['event']} at {e['time']}" for e in _after(events, ("strip_moved",), survey["created"])]
    entry("marker_survey", survey_id, survey, reasons, "marker survey (calib.survey_markers)")

    # photometric (D40): filled values per camera; a refused difference makes it stale
    cams = sorted(config["calibration"]["cameras"])
    photo = config.get("photometric") or {}
    unset = [f"photometric.{cam}.{k}" for cam in cams for k in ("exposure", "white_balance", "gain")
             if (photo.get(cam) or {}).get(k) is None]
    if unset:
        report["photometric"] = {"status": "missing", "calib_id": None,
                                 "reasons": [f"not set: {', '.join(unset)}"]}
    else:
        last = {}
        for e in events:
            if e["event"] in ("photometric_change", "photometric_mismatch"):
                last[e.get("cam")] = e
        reasons = [f"check_lock refused {cam} at {e['time']}" for cam, e in last.items()
                   if e["event"] == "photometric_mismatch"]
        report["photometric"] = {"status": "stale" if reasons else "ok", "calib_id": None, "reasons": reasons,
                                 **({"redo": "photometric (calib.run photometric)"} if reasons else {})}

    flat_id = (config.get("flat_field") or {}).get("calib_id")
    entry("flat_field", flat_id, _load(calib_dir, flat_id), [], "flat-field")

    color_id = (config.get("color_calib") or {}).get("calib_id")
    color = _load(calib_dir, color_id)
    reasons = []
    if color:
        used = color.get("photometric") or {}
        for cam in cams:
            now = {k: (photo.get(cam) or {}).get(k) for k in ("exposure", "white_balance", "gain")}
            then = {k: (used.get(cam) or {}).get(k) for k in now}
            if now != then:
                reasons.append(f"photometric.{cam} is {now}, the colour calibration was made with {then}")
        if color.get("lamp_state_for_capture") != photo.get("lamp_state_for_capture"):
            reasons.append("photometric.lamp_state_for_capture changed since the colour calibration")
        if not flat_id:
            reasons.append("flat_field.calib_id missing")
        elif color.get("flat_field_calib_id") != flat_id:
            reasons.append(f"made with flat-field {color.get('flat_field_calib_id')}; the active one is {flat_id}")
    entry("color", color_id, color, reasons, "color (reference; flat-field first if it is missing)")
    if color_id is None and not flat_id:
        report["color"]["reasons"].append("flat_field.calib_id missing")

    alerts = [e for e in events if e["event"] == "scan_alert"]
    drift = [e for e in events if e["event"] == "color_drift_alert"]
    photometric = [e for e in events if e["event"] == "photometric_change"]
    return {"stages": report,
            "scan_alerts": alerts[-3:],
            "color_drift_alerts": drift[-3:],
            "photometric_changes_logged": len(photometric),
            "note": "photometric changes are logged only while photometric.<cam> is null (D40)"}
