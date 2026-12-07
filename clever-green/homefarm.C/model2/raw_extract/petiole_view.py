"""Petiole display: both existing petiole models drawn on one picture per photo. Display only, nothing enters a record.

python -I petiole_view.py RUN_DIR PHOTO_DIR   -> RUN_DIR/validation/petioles/<stem>.jpg, <stem>_g4_prob.png

- G4 line model: U-Net/ResNet-34 (phone_analysis/kaggle/organ_axial_kernel.py), weights organ_g4r3/output/final.pt
  (46 photos, unregistered), whole photo resized to long side 1024 as in runs/261201_organ_g4r3/CONTRACT.md.
  Drawn as a probability shade (no cut-off chosen); the raw map is saved as 8-bit PNG (value = probability x 255).
- K2 keypoints: read from RUN_DIR/photos/<stem>/core/raw.json (exists only where a canopy box was found).
Both are proposals; no label exists for these photos.
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from phone_analysis.common import read_image  # noqa: E402
from phone_analysis.kaggle import organ_axial_kernel as g4  # noqa: E402

G4_WEIGHTS = Path("C:/homefarm_data/homefarm_c_work/organ_g4r3/output/final.pt")
SHOW_PX, INFER_PX = 1600, 1024


def main():
    run, photos = Path(sys.argv[1]), Path(sys.argv[2])
    out = run / "validation" / "petioles"
    out.mkdir(parents=True, exist_ok=True)
    model = g4.build_model(pretrained=False)
    model.load_state_dict(torch.load(G4_WEIGHTS, map_location="cpu"))
    model.eval()
    for rec in sorted((run / "photos").glob("*/core/raw.json")):
        stem = rec.parents[1].name
        src = next(photos.glob(stem + ".*"))
        full = np.asarray(read_image(src).convert("RGB"))
        h, w = full.shape[:2]
        prob = g4.predict_whole(model, full, (0, 0, w, h), INFER_PX, torch.device("cpu"))
        s = SHOW_PX / max(h, w)
        show = cv2.resize(full, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)
        del full
        p = cv2.resize(prob, show.shape[1::-1])[..., None]
        cv2.imwrite(str(out / f"{stem}_g4_prob.png"), np.round(cv2.resize(prob, show.shape[1::-1]) * 255).astype(np.uint8))
        img = (show * (1 - 0.75 * p) + np.array([255, 0, 255]) * 0.75 * p).astype(np.uint8)   # magenta shade = G4 probability
        img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
        pets = json.loads(rec.read_text(encoding="utf-8")).get("petioles", [])
        for pet in pets:
            pts = [pet["points"][k] for k in ("base", "mid_model", "junction")]
            xy = [(round(q["x"] * s), round(q["y"] * s)) for q in pts if q["visibility"]]   # visibility-0 points carry no x,y
            cv2.polylines(img, [np.array(xy, np.int32)], False, (0, 255, 0), 3, cv2.LINE_AA)
            for (x, y), c in zip(xy[::max(1, len(xy) - 1)], ((255, 128, 0), (0, 0, 255))):   # first = base (blue), last = junction (red)
                cv2.circle(img, (x, y), 8, c, -1, cv2.LINE_AA)
            cv2.putText(img, f"{pet['petiole_local_id']} {pet['box']['score']:.2f}", xy[len(xy) // 2], cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2, cv2.LINE_AA)
        cv2.imwrite(str(out / f"{stem}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
        print(stem, "g4 prob max %.2f mean %.4f" % (prob.max(), prob.mean()), "k2", len(pets), flush=True)


if __name__ == "__main__":
    main()
