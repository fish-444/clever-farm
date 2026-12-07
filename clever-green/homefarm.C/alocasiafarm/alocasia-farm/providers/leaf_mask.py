"""Leaf masks for the leaf self-deviation values (decision C40, Part C). Switch: FARM_LEAF_MASK=sam|off (default off).

    SamLeafMasker   one mask per counted leaf box, from the public, untuned SAM 2.1 base+ named in
                    homefarm.C config/config.json -> providers.sam (sha256 checked when it is built)

Masks are **proposals** (not human answers); every value made from them says so (MASK_SOURCE).
The photo goes to SAM at full size with one box prompt per leaf, the same way runs/261202_leaf_deviation_v2 made
its masks, so app values and the run values come from the same kind of mask.

torch / sam2 are imported only here, only when a masker is built. A failure never stops a scan: the caller gets
None plus the reason, which is also kept in STATE for /api/engine.
"""

import os
import sys
import time

from .phone_analysis import homefarm_root

MODE_ENV = "FARM_LEAF_MASK"
MASK_SOURCE = "sam2.1_base_plus · 제안"
# What /api/engine shows about the mask engine. Updated by get() and by the caller after each scan.
STATE: dict = {}
_MASKER = None


def mode() -> str:
    return "sam" if os.environ.get(MODE_ENV, "off").strip().lower() == "sam" else "off"


def _reset_state() -> None:
    STATE.clear()
    STATE.update({"mode": mode(), "connected": False, "reason": "" if mode() == "sam" else f"꺼짐 ({MODE_ENV}=off)",
                  "source": MASK_SOURCE, "load_seconds": None, "last_seconds": None, "last_leaves": None})


_reset_state()


class SamLeafMasker:
    """SAM 2.1 base+ box prompts. Built once; set_image + one predict per box per photo."""

    name = MASK_SOURCE

    def __init__(self):
        root = homefarm_root()
        if root not in sys.path:
            sys.path.append(root)
        from phone_analysis import common
        from phone_analysis.providers.sam import load_model
        cfg = common.load(common.REPO_ROOT / "config" / "config.json")["providers"]["sam"]
        self.model, self.weights_sha256 = load_model(cfg["repository"], cfg["runtime"], cfg["checkpoint"],
                                                     cfg["checkpoint_sha256"], cfg["model_config"], cfg["threads"])
        self.model_name = cfg["model_name"]
        from sam2.sam2_image_predictor import SAM2ImagePredictor
        self.predictor = SAM2ImagePredictor(self.model)

    def masks(self, rgb, boxes) -> list:
        """rgb: H x W x 3 uint8 (upright photo); boxes: [(x1, y1, x2, y2)] in photo pixels.
        -> [(bool mask H x W, sam score)] in the same order."""
        import numpy as np
        import torch
        out = []
        with torch.inference_mode():
            self.predictor.set_image(rgb)
            for b in boxes:
                m, s, _ = self.predictor.predict(box=np.array(b[:4], np.float32), multimask_output=False)
                out.append((m[0].astype(bool), float(s[0])))
        return out


def set_masker(masker) -> None:
    """Tests: put a fake masker in place (None clears it)."""
    global _MASKER
    _MASKER = masker
    _reset_state()
    if masker is not None:
        STATE.update({"mode": "sam", "connected": True, "reason": ""})


def get():
    """-> (masker or None, reason). Built on first use (the first scan pays the load time)."""
    global _MASKER
    if _MASKER is not None:
        return _MASKER, ""
    if mode() != "sam":
        _reset_state()
        return None, STATE["reason"]
    if STATE.get("reason") and not STATE.get("connected") and STATE.get("failed"):
        return None, STATE["reason"]                    # do not retry a failed load on every scan
    t0 = time.time()
    try:
        _MASKER = SamLeafMasker()
    except Exception as e:                              # weights missing, sha differs, sam2 not importable, memory
        why = f"{type(e).__name__}: {str(e)[:160]}"
        STATE.update({"connected": False, "reason": why, "failed": True})
        print(f"[잎 마스크] 연결 안 됨 — 편차 값 없음 ({why})")
        return None, why
    STATE.update({"mode": "sam", "connected": True, "reason": "", "load_seconds": round(time.time() - t0, 1),
                  "weights_sha256": _MASKER.weights_sha256, "model_name": _MASKER.model_name})
    print(f"[잎 마스크] {_MASKER.model_name} ({STATE['load_seconds']} s)")
    return _MASKER, ""
