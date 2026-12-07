import json

import calib_synth as synth
import pytest

PAIR_COUNT = 24


@pytest.fixture(scope="session")
def board_cfg() -> dict:
    return json.loads(synth.EXAMPLE.read_text(encoding="utf-8"))["calibration"]["board"]


@pytest.fixture(scope="session")
def sheet(board_cfg):
    return synth.texture(board_cfg)


@pytest.fixture(scope="session")
def pairs(board_cfg, sheet):
    """Synthetic stereo pairs (camera 1 image, camera 2 image) of the board in different poses."""
    return [synth.render_pair(sheet, *pose) for pose in synth.poses(board_cfg, PAIR_COUNT)]


@pytest.fixture
def config_path(tmp_path):
    return synth.write_config(tmp_path)
