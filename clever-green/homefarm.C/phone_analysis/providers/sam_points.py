"""SAM 2.1 prompted along a drawn line (decision C39, phase G1): one mask proposal per owner-drawn petiole line.

New file next to `sam.py`, which is not changed: it reuses `sam.load_model` and the `_Sam` set-up (the same public,
untuned SAM 2.1 checkpoint of the config `providers.sam`). The output is a PROPOSAL, labelled with the model and
checkpoint; the owner accepts or rejects it on the organ page. Nothing here is a result.

Prompt per line (values in config/organs.json `sam`): `points_per_line` positive points evenly spaced along the line
(by arc length), plus, when `use_box` is on, the line's bounding box padded by the line width.
"""

import time

import numpy as np
from PIL import Image

from phone_analysis import segcopy
from phone_analysis.providers.sam import _Sam


def points_along(points, n: int) -> np.ndarray:
    """n points evenly spaced by arc length along a polyline [[x, y], ...] (ends included)."""
    p = np.asarray(points, np.float64).reshape(-1, 2)
    if len(p) == 1 or n <= 1:
        return p[:1].repeat(max(1, n), axis=0)
    seg = np.hypot(*np.diff(p, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    t = np.linspace(0.0, s[-1], n)
    return np.stack([np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])], axis=1)


class SamLinePrompt(_Sam):
    """One mask per drawn line on one image (item pixels in, item-pixel polygons out)."""

    name = "sam_line_prompt"

    def __init__(self, config: dict, prompt_cfg: dict) -> None:
        super().__init__(config)
        self.prompt = prompt_cfg

    def detect_lines(self, image: Image.Image, lines: list[dict]) -> list[dict]:
        """lines: [{"axial_id", "points" [[x, y], ...], "width_px"}] -> [{"axial_id", "polygons", "sam_score", "prompt"}]."""
        import torch
        from sam2.sam2_image_predictor import SAM2ImagePredictor

        rgb, scale = segcopy.make(image, self.cfg["max_side_px"], self.segcopy)
        predictor = SAM2ImagePredictor(self.model, max_hole_area=0, max_sprinkle_area=0)
        out, start = [], time.time()
        with torch.inference_mode():
            predictor.set_image(rgb)
            for line in lines:
                pts = points_along(line["points"], int(self.prompt["points_per_line"]))
                kwargs = {"point_coords": (pts * scale).astype(np.float32), "point_labels": np.ones(len(pts), np.int32), "multimask_output": False}
                box = None
                if self.prompt["use_box"]:
                    pad = float(line["width_px"]) * float(self.prompt["box_pad_widths"])
                    p = np.asarray(line["points"], np.float64)
                    box = [float(p[:, 0].min() - pad), float(p[:, 1].min() - pad), float(p[:, 0].max() + pad), float(p[:, 1].max() + pad)]
                    kwargs["box"] = (np.asarray(box, np.float32) * scale)
                found, scores, _ = predictor.predict(**kwargs)
                out.append({"axial_id": line["axial_id"], "polygons": self._polygons(found[0] > 0, scale) or None,
                            "sam_score": round(float(scores[0]), 4), "prompt": {"points": pts.round(1).tolist(), "box": box}})
        self.info["seconds_last_image"] = round(time.time() - start, 1)
        return out
