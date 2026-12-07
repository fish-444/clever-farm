"""SAM 2.1 providers: `sam_box_prompt` (one mask per given box) and `sam_auto` (automatic masks).

The model is the public, untuned SAM 2.1 named in the config `providers.sam`, so its masks are
label proposals only (COMMON rule 2). Nothing is downloaded: the config names the sam2 code
(`repository`, plus `runtime` for its small dependencies) and the checkpoint, whose sha256 is
checked when the config gives one.

The image is shrunk to `max_side_px` before SAM sees it (SAM's own input is 1024 px, and the
automatic generator holds many full-size masks in memory); polygons are scaled back to the photo.
"""

import hashlib
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

from phone_analysis import masks as masks_mod
from phone_analysis import segcopy
from phone_analysis.common import EXIT_BAD_CONFIG, ToolError, repo_path


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_model(repository: str | None, runtime: str | None, checkpoint: str, checkpoint_sha256: str | None,
               model_config: str, threads: int):
    """-> (sam2 model, sha256 of the checkpoint). Raises ToolError when a part is missing."""
    path = repo_path(checkpoint)
    if not path.is_file():
        raise ToolError(EXIT_BAD_CONFIG, f"SAM checkpoint not found: {path}")
    sha = file_sha256(path)
    if checkpoint_sha256 and sha != checkpoint_sha256:
        raise ToolError(EXIT_BAD_CONFIG, f"SAM checkpoint sha256 differs from the config: {path}")
    for extra in (runtime, repository):
        if extra and str(repo_path(extra)) not in sys.path:
            sys.path.insert(0, str(repo_path(extra)))
    try:
        import torch
        from sam2.build_sam import build_sam2
    except ImportError as exc:
        raise ToolError(EXIT_BAD_CONFIG, f"SAM 2 cannot be imported ({exc}); see README 'SAM on this PC'") from exc
    torch.set_num_threads(threads)
    return build_sam2(model_config, str(path), device="cpu", apply_postprocessing=False), sha


def shrink(image: Image.Image, max_side_px: int) -> tuple[np.ndarray, float]:
    """-> (RGB array with its long side <= max_side_px, scale = small / original)."""
    scale = min(1.0, max_side_px / max(image.size))
    if scale < 1.0:
        image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
    return np.asarray(image.convert("RGB")), scale


def _unscale(polygons: list, scale: float) -> list:
    return [[[x / scale, y / scale] for x, y in polygon] for polygon in polygons]


class _Sam:
    def __init__(self, config: dict) -> None:
        self.cfg = config["providers"]["sam"]
        self.polygon = config["proposals"]
        self.segcopy = config["segcopy"]  # the model sees the segmentation copy; numbers are never read from it
        self.model, sha = load_model(self.cfg["repository"], self.cfg["runtime"], self.cfg["checkpoint"],
                                     self.cfg["checkpoint_sha256"], self.cfg["model_config"], self.cfg["threads"])
        self.info = {"model": self.cfg["model_name"], "public_untuned": self.cfg["public_untuned"],
                     "weights_sha256": sha, "max_side_px": self.cfg["max_side_px"], "segmentation_copy": segcopy.describe(self.segcopy)}

    def _polygons(self, mask: np.ndarray, scale: float) -> list:
        return _unscale(masks_mod.mask_to_polygons(mask, self.polygon["polygon_tolerance_px"],
                                                   self.polygon["min_part_share"]), scale)


class SamBoxPrompt(_Sam):
    """One mask per prompt box. Canopy boxes are passed through without a mask."""

    name = "sam_box_prompt"

    def detect(self, image: Image.Image, prompts: list[dict] | None = None) -> dict:
        import torch
        from sam2.sam2_image_predictor import SAM2ImagePredictor

        if prompts is None:
            raise ToolError(EXIT_BAD_CONFIG, "sam_box_prompt needs prompt boxes")
        rgb, scale = segcopy.make(image, self.cfg["max_side_px"], self.segcopy)
        predictor = SAM2ImagePredictor(self.model, max_hole_area=0, max_sprinkle_area=0)
        start = time.time()
        boxes, out = [], []
        with torch.inference_mode():
            predictor.set_image(rgb)
            for prompt in prompts:
                box = dict(prompt)
                boxes.append(box)
                if box["cls"].lower() == "canopy":
                    out.append(None)
                    continue
                xyxy = np.array([box["x1"], box["y1"], box["x2"], box["y2"]], np.float32) * scale
                found, scores, _ = predictor.predict(box=xyxy, multimask_output=False)
                box["sam_score"] = round(float(scores[0]), 4)
                out.append(self._polygons(found[0] > 0, scale) or None)
        self.info["seconds_last_photo"] = round(time.time() - start, 1)
        return {"boxes": boxes, "masks": out, "img_size": image.size}


class SamAuto(_Sam):
    """Automatic masks, for photos without boxes. Every mask is class `leaf` until a human says so."""

    name = "sam_auto"

    def detect(self, image: Image.Image, prompts: list[dict] | None = None) -> dict:
        import torch
        from sam2.automatic_mask_generator import SAM2AutomaticMaskGenerator

        rgb, scale = segcopy.make(image, self.cfg["max_side_px"], self.segcopy)
        generator = SAM2AutomaticMaskGenerator(self.model, **self.cfg["auto_generator_args"])
        start = time.time()
        with torch.inference_mode():
            found = generator.generate(rgb)
        boxes, out = [], []
        for item in sorted(found, key=lambda m: -m["area"]):
            polygons = self._polygons(item["segmentation"], scale)
            if not polygons:
                continue
            x1, y1, x2, y2 = masks_mod.polygons_box(polygons)
            boxes.append({"cls": "leaf", "conf": round(float(item["predicted_iou"]), 4), "x1": x1, "y1": y1,
                          "x2": x2, "y2": y2, "area": (x2 - x1) * (y2 - y1), "origin": "sam_auto"})
            out.append(polygons)
        self.info["seconds_last_photo"] = round(time.time() - start, 1)
        return {"boxes": boxes, "masks": out, "img_size": image.size}
