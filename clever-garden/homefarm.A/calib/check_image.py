"""Detect the ChArUco board in one local image and judge the image.

Output: JSON `file`, `corners`, `cells_hit`, `sharpness`, `verdict`, `advice`.
`verdict`: `ok`, `too_few_corners`, `no_board`, `blurred`. The verdict is a result, not a
gate: the exit code is 0 for every verdict. The image is not added to any session.

Use: python -m calib.check_image --config config/config.json --image <file.jpg>
"""

from pathlib import Path

from calib import board as board_mod
from calib.common import EXIT_OK, load, make_parser, run_cli

TOOL = "check_image"


def run(args) -> tuple[int, dict]:
    calibration = load(args.config)["calibration"]
    board = board_mod.build_board(calibration["board"])
    report, _ = board_mod.check(board_mod.read_image(args.image), board, calibration["gates"])
    return EXIT_OK, {"file": args.image.as_posix(), **report}


def main(argv: list[str] | None = None) -> int:
    parser = make_parser(TOOL, "Check one image for the calibration board.")
    parser.add_argument("--image", type=Path, required=True)
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
