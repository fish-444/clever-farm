"""Prompt 05 G, H: photometric search, flat-field, colour correction, ambient check.

Synthetic scene camera: a flat bed with the colour-reference slot marker (ArUco id of
`color_ref.slot`, bed dictionary) and its patch(es); exposure, gain and white balance scale the
image like a simple camera; vignetting and a colour cast are injected. Every number in the camera
model is a made-up test input, not a homefarm value.
Tolerances: photometric level within the config tolerance (0.05); flat field: residual
non-uniformity below 2 % (vignetting 30 %); colour correction residual below 1.5 (0-255 units,
cast up to 25 %); the ambient ratio exactly as injected.
"""

import json
from typing import ClassVar

import calib_synth as synth
import cv2
import numpy as np
import pytest

from calib import color as color_mod
from calib import photometric as photo_mod
from pi.hw.fake import FakeLampSwitch

PX_PER_MM = 4
SIZE = (1280, 720)
CENTRE = (400, 360)  # slot marker centre, px


def _config(tmp_path, patches=1, patch_values=None) -> dict:
    config = json.loads(synth.write_config(tmp_path).read_text(encoding="utf-8"))
    slot = dict(config["color_ref"]["slot"], patches=patches)
    config["color_ref"]["position"] = {"strip": "front", "marker_id": slot["marker_id"],
                                       "marker_mm": 30.0, "patch_offset_mm": slot["patch_offset_mm"],
                                       "patch_size_mm": slot["patch_size_mm"], "patches": patches}
    config["color_ref"]["patch_values"] = patch_values
    return config


def scene(config: dict, patch_rgb: list[list[float]]) -> np.ndarray:
    """Reflectance image (0..1, BGR) with the slot marker and the patches (RGB reflectances)."""
    image = np.full((SIZE[1], SIZE[0], 3), 0.35, np.float32)
    position = config["color_ref"]["position"]
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, config["bed_markers"]["dictionary"]))
    side = round(30 * PX_PER_MM)
    marker = cv2.aruco.generateImageMarker(dictionary, position["marker_id"], side).astype(np.float32) / 255
    white = np.ones((side + 40, side + 40), np.float32)
    white[20:-20, 20:-20] = marker * 0.85 + 0.05
    y0, x0 = CENTRE[1] - side // 2 - 20, CENTRE[0] - side // 2 - 20
    image[y0:y0 + side + 40, x0:x0 + side + 40] = white[..., None]
    (ox, oy), (w, h) = position["patch_offset_mm"], position["patch_size_mm"]
    count = len(patch_rgb)
    for k, rgb in enumerate(patch_rgb):
        px0 = round(CENTRE[0] + (ox - w / 2 + k * w / count) * PX_PER_MM)
        px1 = round(CENTRE[0] + (ox - w / 2 + (k + 1) * w / count) * PX_PER_MM)
        py0, py1 = round(CENTRE[1] + (oy - h / 2) * PX_PER_MM), round(CENTRE[1] + (oy + h / 2) * PX_PER_MM)
        image[py0:py1, px0:px1] = np.array(rgb[::-1], np.float32)
    return image


class SceneCamera:
    """exposure x (1 + gain / 50) scales the light; white balance T: R x T/4600, B x 4600/T."""

    RANGES: ClassVar[dict] = {"exposure": (1, 1000), "white_balance": (2800, 6500), "gain": (0, 100)}

    def __init__(self, reflect: np.ndarray, vignette: float = 0.0, cast=(1.0, 1.0, 1.0)) -> None:
        self.reflect, self.values = reflect, {"exposure": 200, "white_balance": 4600, "gain": 0}
        h, w = reflect.shape[:2]
        yy, xx = np.mgrid[0:h, 0:w]
        r2 = ((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2
        self.vig = (1 - vignette * r2 / 2).astype(np.float32)[..., None]
        self.cast = np.array(cast[::-1], np.float32)  # given RGB, stored BGR
        self.light = 1.0

    def control_range(self, name):
        return self.RANGES[name]

    def set_controls(self, values):
        self.values.update({k: v for k, v in values.items() if k in self.RANGES})
        return {"accepted": list(values), "refused": []}

    def capture(self):
        v = self.values
        scale = v["exposure"] / 400 * (1 + v["gain"] / 50) * self.light
        wb = np.array([4600 / v["white_balance"], 1.0, v["white_balance"] / 4600], np.float32)  # B, G, R
        image = self.reflect * self.vig * self.cast * wb * scale * 255
        return np.clip(image, 0, 255).astype(np.uint8)


def test_photometric_snippet_keeps_the_patch_mid_range_and_unclipped(tmp_path):
    config = _config(tmp_path)
    camera = SceneCamera(scene(config, [[0.7, 0.7, 0.7]]), cast=(1.15, 1.0, 0.85))
    out = photo_mod.run(config, {"cam01": camera}, lamp=FakeLampSwitch())
    result = out["cameras"]["cam01"]
    assert out["config_written"] is False and out["lamp_on"] is True
    assert result["ok"] and not result["clipped"]
    assert abs(result["level"] - config["photometric"]["search"]["target_level"]) <= 0.05
    assert abs(np.log(result["rb"])) < 0.05  # grey patch comes out grey
    snippet = out["snippet"]["photometric"]["cam01"]
    camera.set_controls(snippet)
    image = camera.capture()
    stats = color_mod.patch_stats(image, color_mod.patch_polygons(image, config))
    assert not stats[0]["clipped"] and max(stats[0]["rgb"]) < 250


def test_photometric_refuses_without_the_slot_position(tmp_path):
    config = _config(tmp_path)
    config["color_ref"]["position"] = None
    with pytest.raises(color_mod.ToolError, match="color_ref.position"):
        photo_mod.run(config, {"cam01": SceneCamera(np.zeros((10, 10, 3), np.float32))}, lamp=FakeLampSwitch())


def test_flat_field_flattens_a_vignetted_sheet(tmp_path):
    rng = np.random.default_rng(4)
    sheet = SceneCamera(np.full((SIZE[1], SIZE[0], 3), 0.8, np.float32), vignette=0.3)
    frames = []
    for _ in range(6):  # the rail moves the sheet texture under the camera
        sheet.reflect = (0.8 + rng.normal(0, 0.02, (SIZE[1], SIZE[0], 1))).astype(np.float32).repeat(3, 2)
        frames.append(sheet.capture())
    gain = color_mod.gain_map(frames, sigma_px=25)
    sheet.reflect = np.full((SIZE[1], SIZE[0], 3), 0.8, np.float32)
    raw = sheet.capture().astype(float)
    flat = color_mod.apply_flatfield(sheet.capture(), gain).astype(float)
    inner = (slice(40, -40), slice(40, -40))
    assert raw[inner].std() / raw[inner].mean() > 0.05
    assert flat[inner].std() / flat[inner].mean() < 0.02


def test_colour_correction_removes_a_known_cast(tmp_path):
    truth = np.array([[200, 200, 200], [180, 60, 50], [50, 170, 60], [40, 60, 180], [120, 120, 120]], float)
    cast = np.array([[1.20, 0.05, 0.0], [0.0, 1.0, 0.04], [0.02, 0.0, 0.78]])
    measured = truth @ cast.T
    fit = color_mod.fit_correction(measured, truth)
    assert fit["chosen"] == "matrix" and fit["matrix"]["residual_rms"] < 1.5
    assert fit["gains"]["residual_rms"] > fit["matrix"]["residual_rms"]
    corrected = color_mod.apply_correction(measured, fit)
    assert np.abs(corrected - truth).max() < 1.5
    # one grey patch: only gains can be fitted
    grey = color_mod.fit_correction(measured[:1], truth[:1])
    assert grey["chosen"] == "gains" and "matrix" not in grey


def test_reference_patches_are_found_and_measured(tmp_path):
    rgb = [[0.6, 0.6, 0.6], [0.7, 0.2, 0.2], [0.2, 0.6, 0.2], [0.2, 0.2, 0.7]]
    config = _config(tmp_path, patches=4)
    image = SceneCamera(scene(config, rgb)).capture()
    stats = color_mod.patch_stats(image, color_mod.patch_polygons(image, config))
    scale = 200 / 400 * 255
    for got, want in zip(stats, rgb):
        assert np.allclose(got["rgb"], np.array(want) * scale, atol=1.5)


def test_ambient_ratio_fires_its_todo_above_the_limit(tmp_path):
    config = _config(tmp_path)
    reflect = scene(config, [[0.7, 0.7, 0.7]])

    class AmbientCamera(SceneCamera):
        def __init__(self, lamp, stray):
            super().__init__(reflect)
            self.lamp, self.stray = lamp, stray

        def capture(self):
            self.light = 1.0 + self.stray if self.lamp.is_on() else self.stray
            return super().capture()

    lamp = FakeLampSwitch()
    with pytest.raises(color_mod.ToolError, match="ambient.max_ambient_ratio"):
        color_mod.ambient_ratio(config, AmbientCamera(lamp, 0.1), lamp)
    config["ambient"]["max_ambient_ratio"] = 0.05
    dark = color_mod.ambient_ratio(config, AmbientCamera(lamp, 0.02), lamp)
    assert dark["ok"] and dark["todo_ko"] == "" and dark["ratio"] == pytest.approx(0.02 / 1.02, abs=0.01)
    bright = color_mod.ambient_ratio(config, AmbientCamera(lamp, 0.2), lamp)
    assert not bright["ok"] and bright["todo_ko"] == "외부 빛 차단 필요"
    assert lamp.is_on()  # the lamp is back on afterwards
