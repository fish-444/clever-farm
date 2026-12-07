import json

import calib_synth as synth
import cv2
import numpy as np

from calib import board as board_mod
from calib import check_image, make_board


def _check(config_path, tmp_path, image) -> dict:
    path = tmp_path / "image.jpg"
    board_mod.write_image(path, image)
    code, result = synth.call(check_image, ["--config", config_path, "--image", path])
    assert code == 0
    return result


def test_make_board_writes_pdf_and_png(config_path, tmp_path, board_cfg):
    code, result = synth.call(make_board, ["--config", config_path, "--out-dir", tmp_path / "board"])
    assert code == 0 and result["square_mm_nominal"] == board_cfg["square_mm_nominal"]
    pdf, png = (tmp_path / "board" / name.rsplit("/", 1)[1] for name in result["files"])
    assert pdf.read_bytes().startswith(b"%PDF-") and pdf.read_bytes().rstrip().endswith(b"%%EOF")

    page = board_mod.read_image(png)
    px_per_mm = board_cfg["dpi"] / 25.4
    expected = tuple(round(mm * px_per_mm) for mm in board_cfg["page_mm"])
    assert (page.shape[1], page.shape[0]) == expected
    found = board_mod.detect(page, board_mod.build_board(board_cfg))
    inner_corners = (board_cfg["squares_x"] - 1) * (board_cfg["squares_y"] - 1)
    assert len(found.ids) == inner_corners
    # printed square size: distance between neighbouring corners 0 and 1
    by_id = dict(zip(found.ids.tolist(), found.corners))
    square_px = float(np.linalg.norm(by_id[1] - by_id[0]))
    assert abs(square_px / px_per_mm - board_cfg["square_mm_nominal"]) < 0.1


def test_make_board_refuses_board_larger_than_page(tmp_path, board_cfg):
    config_path = synth.write_config(tmp_path, board={**board_cfg, "page_mm": [210, 148]})
    code, result = synth.call(make_board, ["--config", config_path, "--out-dir", tmp_path / "board"])
    assert code == 4 and "does not fit" in result["error"]
    assert not (tmp_path / "board").exists()


def test_good_image_is_ok(config_path, tmp_path, pairs):
    result = _check(config_path, tmp_path, pairs[0][0])
    assert result["verdict"] == "ok" and result["corners"] >= 12 and result["cells_hit"]


def test_blank_image_is_no_board(config_path, tmp_path):
    blank = np.full((synth.SIZE[1], synth.SIZE[0]), synth.BACKGROUND, np.uint8)
    result = _check(config_path, tmp_path, blank)
    assert result["verdict"] == "no_board" and result["corners"] == 0 and result["cells_hit"] == []


def test_blurred_image_is_blurred(config_path, tmp_path, pairs):
    result = _check(config_path, tmp_path, cv2.GaussianBlur(pairs[5][0], (0, 0), 2.5))
    assert result["verdict"] == "blurred" and "blurred" in result["advice"]


def test_cropped_board_is_too_few_corners(config_path, tmp_path, board_cfg, sheet):
    # board centre far to the left: only its right-hand columns are inside the image
    rotation, translation = synth.pose(board_cfg, (-370, 0, 500), (0, 0, 0))
    result = _check(config_path, tmp_path, synth.render(sheet, synth.K1, synth.D1, rotation, translation))
    gates = json.loads(config_path.read_text(encoding="utf-8"))["calibration"]["gates"]
    assert result["verdict"] == "too_few_corners"
    assert 0 < result["corners"] < gates["min_corners_per_view"]


def test_unreadable_image_is_exit_4(config_path, tmp_path):
    code, result = synth.call(check_image, ["--config", config_path, "--image", tmp_path / "none.jpg"])
    assert code == 4 and result["ok"] is False


def test_bad_command_line_is_json_exit_4(config_path):
    code, result = synth.call(check_image, ["--config", config_path])
    assert code == 4 and "command line" in result["error"]
