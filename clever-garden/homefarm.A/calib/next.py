"""What to do next in the calibration (prompt 05 A).

Use: python -m calib.next --config config/config.json
Reads `calib.status` (the stages, the config and any unfinished session) and prints ONE JSON line
`{stage, next_cmd, todo_ko, reason}` (plus `open_session` when one is unfinished). It changes
nothing. Order (docs/calibration.md, eight steps): cameras and board -> 1 settings lock ->
2 intrinsics -> markers (print, measure) -> rail and LEDs built -> photometric (8a) ->
3 cross-lane stereo -> 4 rail -> 5 marker survey -> 8 colour (flat-field, reference, ambient) ->
6/7 scans and the step block (prompt 07).
"""

from __future__ import annotations

from calib import bed_markers as markers_mod
from calib import lock as lock_mod
from calib import session as session_mod
from calib.common import EXIT_OK, load, make_parser, run_cli
from calib.run import open_session
from calib.stages import stage_report
from pi.config_loader import missing_values

TOOL = "next"
CMD = "python -m calib.run {} --config {}"
MOTION_KEYS = ["motion.x_travel_mm", "motion.park_x_mm", "motion.home_end", "motion.dc.duty",
               "motion.dc.home_drive_s", "motion.dc.speed_mm_s.+", "motion.dc.speed_mm_s.-"]


def decide(config: dict, config_path: str, calib_dir=None) -> dict:
    calibration = config["calibration"]
    cams = session_mod.cameras(config)
    stages = stage_report(config, calib_dir)["stages"]
    events = lock_mod.read_events(calib_dir)

    def step(stage: str, cmd: str, todo: str, reason: str, **extra) -> dict:
        return {"stage": stage, "next_cmd": cmd, "todo_ko": todo, "reason": reason, **extra}

    unset = [cam for cam in cams if not calibration["cameras"][cam]["path"]]
    if unset:
        return step("cameras", f"python -m calib.find_cameras --config {config_path}",
                    "카메라 찾기: 한쪽 렌즈를 가리고 두 번 실행 → --set ... --confirm 으로 경로 저장",
                    f"camera path not set: {unset}")
    if calibration["board"]["square_mm_measured"] is None:
        return step("board", f"python -m calib.make_board --config {config_path}",
                    "보드 인쇄 → 한 칸 크기를 자로 재서 calibration.board.square_mm_measured에 입력",
                    "calibration.board.square_mm_measured is null")
    checked = {e.get("cam") for e in events if e["event"] in ("photometric_change", "photometric_mismatch",
                                                              "geometry_mismatch")}
    if not set(cams) <= checked or stages["photometric"]["status"] == "stale":
        return step("lock", CMD.format("lock", config_path), "카메라 설정 잠금 확인",
                    f"settings lock not checked yet for {sorted(set(cams) - checked)}"
                    if not set(cams) <= checked else "; ".join(stages["photometric"]["reasons"]))
    if stages["intrinsics"]["status"] != "ok":
        folder = open_session(config, "intrinsics", "unmounted")
        cam = cams[0]
        if folder is not None and (folder / session_mod.RESULT_FILE).is_file():
            import json

            done = json.loads((folder / session_mod.RESULT_FILE).read_text(encoding="utf-8"))["cameras"]
            cam = next((c for c in cams if c not in done), cam)
        return step("intrinsics", CMD.format(f"intrinsics --cam {cam} --manual", config_path),
                    "보드를 손에 들고 화면 구석구석, 30–45° 기울여서, 거리를 바꿔 가며 천천히 움직이기 "
                    "(멈추면 자동 저장)", "; ".join(stages["intrinsics"]["reasons"]),
                    **({"open_session": folder.name} if folder else {}))
    markers_unset = missing_values(config, markers_mod.needed_keys(config["bed_markers"]))
    if markers_unset:
        return step("markers", CMD.format("markers make", config_path),
                    "마커 스트립 인쇄·부착 후 자로 재서 bed_markers 값 채우기", f"not set: {', '.join(markers_unset)}")
    motion_unset = missing_values(config, MOTION_KEYS)
    if motion_unset:
        return step("build", "python -m pi.hw_check all",
                    "레일·LED 조립 후 Pi에서 hw_check로 motion 값 채우기 (docs/pi_setup_hw.md)",
                    f"not set: {', '.join(motion_unset)}")
    if stages["photometric"]["status"] != "ok":
        return step("photometric", CMD.format("photometric", config_path),
                    "LED만 켠 상태에서 색 기준판을 화면에 두고 실행 (Pi) → snippet을 config에 붙여 넣기",
                    "; ".join(stages["photometric"]["reasons"]))
    for name, cmd, todo in (
        ("stereo", "stereo", "두 카메라가 함께 보는 곳에 보드를 두고 실행 (레일 스윕 사진이 있으면 재사용)"),
        ("rail", "rail", "보드나 마커가 보이는 상태에서 레일 측정 (Pi)"),
        ("marker_survey", "markers survey --scan <scan_id>", "보드를 베드에 두고 전용 스캔 후 측량"),
        ("flat_field", "color flat-field", "흰 종이를 베드에 깔고 실행 (Pi)"),
        ("color", "color reference", "색 기준판을 슬롯에 두고 실행 (Pi); 다음 color ambient"),
    ):
        if stages[name]["status"] != "ok":
            return step(name, CMD.format(cmd, config_path), todo, "; ".join(stages[name]["reasons"]))
    return step("done", "", "캘리브레이션 단계 모두 ok. 단차 블록 확인은 프롬프트 07 이후 (calib.run step-block)",
                "all stages ok")


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    return EXIT_OK, decide(config, str(args.config).replace("\\", "/"), args.calib_dir)


def main(argv: list[str] | None = None) -> int:
    from pathlib import Path

    parser = make_parser(TOOL, "Print the next calibration step (changes nothing).")
    parser.add_argument("--calib-dir", type=Path, help="default: calib/ in the repository")
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
