"""Make a solved session the current calibration.

Copies `<session>/result.json` to `calib/<calib_id>.json` in the repository and sets
`calibration.current_id` in the config file. Needs `--confirm` (the owner said yes).
Which key is set depends on the mode: intrinsics -> `calibration.intrinsics_current_id` (both
cameras must be solved), stereo -> `calibration.current_id`, rail -> `calibration.rail_current_id`
(a rail result also gets `calib/<calib_id>_rail_report.csv`), flatfield -> `flat_field.calib_id`
(the gain maps are copied to `calib/flatfield_<cam>_<calib_id>.npz`), color ->
`color_calib.calib_id` (prompt 05). With `calibration.auto_activate` true, `calib.run` may
activate without `--confirm`; it is false by default (D39).
On failure: no `--confirm` or no result -> exit code 4; result status is `fail` -> exit code 1.
Nothing is written in either case.

Use: python -m calib.activate --config config/config.json --session <id> --confirm
"""

import json
from pathlib import Path

from calib import session as session_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_GATE_FAILED,
    EXIT_OK,
    REPO_ROOT,
    ToolError,
    load,
    make_parser,
    run_cli,
    save_config,
)
from calib.rail_solve import RAIL_REPORT_FILE
from calib.solve import read_result

TOOL = "activate"


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    folder = session_mod.session_dir(config, args.session)
    result = read_result(folder)
    if result is None:
        raise ToolError(EXIT_BAD_CONFIG, "no result in this session; run calib.solve first")
    rail = result["mode"] == "rail"  # a rail result has no gates; its status is "reported"
    reported = result["mode"] in ("rail", "flatfield", "color")
    if rail and result["stereo_calib_id"] != config["calibration"]["current_id"]:
        raise ToolError(EXIT_BAD_CONFIG, f"this rail result was made with stereo calibration "
                                         f"{result['stereo_calib_id']}, which is not the active one")
    if not reported and result["status"] != "pass":
        failed = [name for name, g in result["gates"].items() if not g["pass"]]
        raise ToolError(EXIT_GATE_FAILED, "result status is fail; not activated", failed_gates=failed)
    missing = [cam for cam in config["calibration"]["cameras"] if cam not in result.get("cameras", {})]
    if result["mode"] == "intrinsics" and missing:
        raise ToolError(EXIT_BAD_CONFIG, f"intrinsics not solved yet for {missing}; solve them in this "
                                         "session first")
    if not args.confirm:
        raise ToolError(EXIT_BAD_CONFIG, "--confirm is required: ask the owner first",
                        calib_id=result["calib_id"])
    calib_dir = args.calib_dir or REPO_ROOT / "calib"
    target = calib_dir / f"{result['calib_id']}.json"
    target.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    files = [target]
    if rail:
        report = calib_dir / f"{result['calib_id']}_rail_report.csv"
        report.write_bytes((folder / RAIL_REPORT_FILE).read_bytes())
        files.append(report)
    if result["mode"] == "flatfield":
        for cam, entry in result["cameras"].items():
            gain = calib_dir / f"flatfield_{cam}_{result['calib_id']}.npz"
            gain.write_bytes((folder / entry["file"]).read_bytes())
            files.append(gain)
    block, key = {"rail": ("calibration", "rail_current_id"),
                  "intrinsics": ("calibration", "intrinsics_current_id"),
                  "flatfield": ("flat_field", "calib_id"),
                  "color": ("color_calib", "calib_id")}.get(result["mode"], ("calibration", "current_id"))
    previous = config[block].get(key)
    config[block][key] = result["calib_id"]
    save_config(args.config, config)
    session_mod.log(folder, TOOL, f"activated {result['calib_id']} (was {previous}) -> {target}")
    return EXIT_OK, {
        "calib_id": result["calib_id"],
        "previous_id": previous,
        "mode": result["mode"],
        "config_key": f"{block}.{key}",
        "files": [*(f.as_posix() for f in files), Path(args.config).as_posix()],
    }


def main(argv: list[str] | None = None) -> int:
    parser = make_parser(TOOL, "Activate a solved calibration.", session="required")
    parser.add_argument("--confirm", action="store_true", help="the owner approved")
    parser.add_argument("--calib-dir", type=Path, help="default: calib/ in the repository")
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
