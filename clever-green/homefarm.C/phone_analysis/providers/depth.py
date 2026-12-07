"""Monocular depth backends (decision C39, phase G2). One interface, replaceable; the first backend is Depth Anything V2
Small through Hugging Face transformers (Apache-2.0, revision pinned in config/organs.json `depth.model`).

A backend takes ONE orientation-applied RGB photo (H x W x 3 uint8) and returns its native float output at the model's
input size, unchanged, plus how that size maps back to the photo. Outputs are proposals (COMMON rule 2): relative values,
no unit, not comparable between photos.
"""

import time

import numpy as np


class DepthBackend:
    name = "base"
    output = "unknown"     # relative_inverse_depth | relative_depth | metric_depth
    nearer = "unknown"     # larger | smaller

    def infer(self, rgb: np.ndarray) -> tuple[np.ndarray, dict]:
        raise NotImplementedError


def photo_to_native(xy, photo_wh, native_hw) -> np.ndarray:
    """Photo pixel coordinates [[x, y], ...] -> native map coordinates [[u, v], ...] (pixel centres aligned)."""
    xy = np.asarray(xy, np.float64).reshape(-1, 2)
    (w_photo, h_photo), (h, w) = photo_wh, native_hw
    return np.stack([(xy[:, 0] + 0.5) * w / w_photo - 0.5, (xy[:, 1] + 0.5) * h / h_photo - 0.5], axis=1)


def native_to_photo(uv, photo_wh, native_hw) -> np.ndarray:
    uv = np.asarray(uv, np.float64).reshape(-1, 2)
    (w_photo, h_photo), (h, w) = photo_wh, native_hw
    return np.stack([(uv[:, 0] + 0.5) * w_photo / w - 0.5, (uv[:, 1] + 0.5) * h_photo / h - 0.5], axis=1)


def bilinear(native: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """Values of a native map at fractional [u, v] (edge-clamped)."""
    h, w = native.shape
    u = np.clip(uv[:, 0], 0, w - 1)
    v = np.clip(uv[:, 1], 0, h - 1)
    u0, v0 = np.floor(u).astype(int), np.floor(v).astype(int)
    u1, v1 = np.minimum(u0 + 1, w - 1), np.minimum(v0 + 1, h - 1)
    fu, fv = u - u0, v - v0
    top = native[v0, u0] * (1 - fu) + native[v0, u1] * fu
    bottom = native[v1, u0] * (1 - fu) + native[v1, u1] * fu
    return top * (1 - fv) + bottom * fv


class DepthAnythingV2HF(DepthBackend):
    name = "depth_anything_v2_hf"
    output = "relative_inverse_depth"
    nearer = "larger"

    def __init__(self, model_id: str, revision: str, threads: int):
        import torch
        import transformers
        from transformers import AutoImageProcessor, AutoModelForDepthEstimation

        torch.set_num_threads(int(threads))
        start = time.perf_counter()
        self.processor = AutoImageProcessor.from_pretrained(model_id, revision=revision)
        self.model = AutoModelForDepthEstimation.from_pretrained(model_id, revision=revision).eval()
        self.torch = torch
        self.info = {"backend": self.name, "model_id": model_id, "revision": revision, "threads": int(threads),
                     "torch": torch.__version__, "transformers": transformers.__version__,
                     "load_s": round(time.perf_counter() - start, 2), "output": self.output, "nearer": self.nearer}

    def infer(self, rgb: np.ndarray) -> tuple[np.ndarray, dict]:
        inputs = self.processor(images=rgb, return_tensors="pt")
        start = time.perf_counter()
        with self.torch.inference_mode():
            out = self.model(**inputs).predicted_depth
        native = out[0].float().numpy().astype(np.float32)
        return native, {"model_input_hw": list(inputs["pixel_values"].shape[-2:]), "native_hw": list(native.shape),
                        "infer_s": round(time.perf_counter() - start, 2)}


def make(cfg_model: dict, threads: int) -> DepthBackend:
    if cfg_model["backend"] == "depth_anything_v2_hf":
        return DepthAnythingV2HF(cfg_model["id"], cfg_model["revision"], threads)
    raise ValueError(f"unknown depth backend {cfg_model['backend']}")
