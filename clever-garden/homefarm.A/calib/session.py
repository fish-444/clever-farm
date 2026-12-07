"""Calibration session folder: `<session_root>/<session_id>/`.

Layout:
  session.json          mode, created, config_hash, board, notes[], captures[]
  images/<cam>/<NNN>.jpg
  log.txt               human-readable detail of every tool run
  result.json           written by calib.solve
A capture is one board pose: one image (intrinsics) or one image per camera (stereo).
In a `rail` session a capture is one shot at one carriage position (`calib.rail_capture`):
`index, pos_idx, cmd_x_mm, direction, shot, images.<cam>.file`; the result also has
`rail_report.csv`.
`flatfield` and `color` sessions (calib.color, prompt 05) hold the sheet / reference frames and
the result (`flatfield_<cam>.npz` for a flat-field).
"""

import json
from datetime import datetime
from pathlib import Path

import numpy as np

from calib import board as board_mod
from calib.common import EXIT_BAD_CONFIG, ToolError

SESSION_FILE = "session.json"
RESULT_FILE = "result.json"
MODES = ("intrinsics", "stereo", "rail", "flatfield", "color")


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def session_root(config: dict) -> Path:
    return Path(config["calibration"]["session_root"])


def session_dir(config: dict, session_id: str) -> Path:
    folder = session_root(config) / session_id
    if not (folder / SESSION_FILE).is_file():
        raise ToolError(EXIT_BAD_CONFIG, f"session not found: {folder}")
    return folder


def read_session(folder: Path) -> dict:
    return json.loads((folder / SESSION_FILE).read_text(encoding="utf-8"))


def write_session(folder: Path, session: dict) -> None:
    text = json.dumps(session, indent=2, ensure_ascii=False) + "\n"
    (folder / SESSION_FILE).write_text(text, encoding="utf-8", newline="\n")


def log(folder: Path, tool: str, text: str) -> None:
    """Append to `<folder>/log.txt` (the session folder, or the session root without a session)."""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "log.txt").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(f"{now()} [{tool}] {text}\n")


def cameras(config: dict) -> list[str]:
    return sorted(config["calibration"]["cameras"])


STILL_WARNING = "보드를 움직이지 마세요"  # shown to the owner as is (the cameras capture one after the other)


def board_shift_px(board, first: Path, second: Path) -> float | None:
    """Largest movement (px) of the board corners seen in both frames of one camera; None if none."""
    a = board_mod.detect(board_mod.read_image(first), board)
    b = board_mod.detect(board_mod.read_image(second), board)
    common = sorted(set(a.ids.tolist()) & set(b.ids.tolist()))
    if not common:
        return None
    pick_a = [int(np.where(a.ids == i)[0][0]) for i in common]
    pick_b = [int(np.where(b.ids == i)[0][0]) for i in common]
    return float(np.linalg.norm(a.corners[pick_a] - b.corners[pick_b], axis=1).max())


def add_capture(config: dict, folder: Path, images: dict[str, Path], still_check: Path | None = None) -> dict:
    """Check the image(s) of one board pose, record them in the session, return the entry.

    `images`: {camera name: image file inside the session folder}.
    Stereo: the pose counts only when both images are ok and share enough corners, and, with
    `still_check` (a second frame of the first camera taken after the other camera's frame), only
    when the board moved by at most `gates.stereo.still_px` between the two frames of that camera.
    """
    gates = config["calibration"]["gates"]
    session = read_session(folder)
    board = board_mod.build_board(session["board"])
    entry: dict = {"index": len(session["captures"]) + 1, "images": {}}
    ids = []
    for cam, path in images.items():
        report, found = board_mod.check(board_mod.read_image(path), board, gates)
        entry["images"][cam] = {"file": Path(path).relative_to(folder).as_posix(), **report}
        ids.append(set(found.ids.tolist()))
    accepted = all(image["verdict"] == "ok" for image in entry["images"].values())
    if session["mode"] == "stereo":
        both = len(images) == len(cameras(config))
        entry["common_corners"] = len(set.intersection(*ids)) if both else 0
        if accepted and entry["common_corners"] < gates["min_corners_per_view"]:
            accepted = False
            for image in entry["images"].values():
                image["advice"] = "keep the whole board visible to both cameras"
        if still_check is not None:
            first = min(images)
            shift = board_shift_px(board, images[first], still_check)
            entry["still_check"] = {"file": Path(still_check).relative_to(folder).as_posix(),
                                    "shift_px": None if shift is None else round(shift, 3),
                                    "limit_px": gates["stereo"]["still_px"]}
            if shift is None or shift > gates["stereo"]["still_px"]:
                accepted = False
                entry["warning"] = STILL_WARNING
                for image in entry["images"].values():
                    image["advice"] = "the board moved between the two cameras' frames; hold it still"
    entry["accepted"] = accepted
    session["captures"].append(entry)
    write_session(folder, session)
    return entry


def accepted_views(session: dict, cam: str) -> list[dict]:
    """Captures usable for `cam`: stereo -> accepted pairs; intrinsics -> ok images of that camera."""
    if session["mode"] == "stereo":
        return [c for c in session["captures"] if c["accepted"]]
    return [c for c in session["captures"]
            if cam in c["images"] and c["images"][cam]["verdict"] == "ok"]


def coverage(views: list[dict], cam: str, grid: list[int]) -> list[list[int]]:
    """Coverage map, `grid[1]` rows of `grid[0]` values: 1 where a board corner has appeared."""
    cells = [[0] * grid[0] for _ in range(grid[1])]
    for view in views:
        for col, row in view["images"][cam]["cells_hit"]:
            cells[row][col] = 1
    return cells


def missing_cells(cover: list[list[int]]) -> list[list[int]]:
    return [[col, row] for row, line in enumerate(cover) for col, hit in enumerate(line) if not hit]


def _third(index: int, count: int, names: tuple[str, str, str]) -> str:
    position = (index + 0.5) / count
    return names[0] if position < 1 / 3 else names[2] if position > 2 / 3 else names[1]


def cell_name(cell: list[int], grid: list[int]) -> str:
    """Words for a grid cell as the camera sees it, e.g. `top-left corner (column 1, row 1)`."""
    vertical = _third(cell[1], grid[1], ("top", "middle", "bottom"))
    horizontal = _third(cell[0], grid[0], ("left", "centre", "right"))
    if (vertical, horizontal) == ("middle", "centre"):
        words = "centre"
    elif vertical == "middle":
        words = f"{horizontal} edge"
    elif horizontal == "centre":
        words = f"{vertical} edge"
    else:
        words = f"{vertical}-{horizontal} corner"
    return f"{words} (column {cell[0] + 1} of {grid[0]}, row {cell[1] + 1} of {grid[1]})"
