"""Kaggle kernel: zero-shot canopy boxes (Grounding DINO; OWLv2 if it cannot load) on the foliage work photos.

Public, untuned model: canopy PROPOSALS for an automatic draft run (label_source auto_draft), never results.
Reads the attached dataset made by phone_analysis.foliage_draft (photos.json + <file_id>.jpg, flat) and
writes /kaggle/working/detections.json: {file_id: [{"box" (original-photo pixels), "score", "phrase"}]}
and run_info.json (model, versions, prompts, thresholds, seconds). No secrets are used or written.
"""

import glob
import json
import os
import subprocess
import sys
import time
import zipfile

INPUT = os.environ.get("HOMEFARM_INPUT", "/kaggle/input")
WORK = os.environ.get("HOMEFARM_WORK", "/kaggle/working")
CFG = {
    "model_id": "IDEA-Research/grounding-dino-base",
    "fallback_model_id": "google/owlv2-base-patch16-ensemble",
    "prompts": ["potted plant", "plant", "alocasia plant"],
    "box_threshold": 0.25,
    "text_threshold": 0.25,
    "transformers_pip": "transformers==4.57.1",
}


def find(name):
    hits = sorted(glob.glob(os.path.join(INPUT, "**", name), recursive=True))
    if not hits:
        for archive in glob.glob(os.path.join(INPUT, "**", "*.zip"), recursive=True):
            target = os.path.join(WORK, "unzipped", os.path.splitext(os.path.basename(archive))[0])
            if not os.path.isdir(target):
                zipfile.ZipFile(archive).extractall(target)
        hits = sorted(glob.glob(os.path.join(WORK, "unzipped", "**", name), recursive=True))
    return hits[0] if hits else None


if os.environ.get("HOMEFARM_SKIP_PIP") != "1":
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", CFG["transformers_pip"]], check=True)

import torch  # noqa: E402
import transformers  # noqa: E402
from PIL import Image  # noqa: E402

photos_json = find("photos.json")
if photos_json is None:
    raise SystemExit("photos.json not found under " + INPUT)
root = os.path.dirname(photos_json)
photos = json.load(open(photos_json, encoding="utf-8"))["photos"]
limit = int(os.environ.get("HOMEFARM_LIMIT", "0")) or None
photos = photos[:limit]
device = "cuda" if torch.cuda.is_available() else "cpu"

used, load_note = None, None
try:
    from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor
    processor = AutoProcessor.from_pretrained(CFG["model_id"])
    model = AutoModelForZeroShotObjectDetection.from_pretrained(CFG["model_id"]).to(device).eval()
    used = CFG["model_id"]
except Exception as exc:  # recorded; the fallback is the other model the prompt names
    load_note = f"{CFG['model_id']} failed to load: {type(exc).__name__}: {exc}"
    print(load_note, flush=True)
    from transformers import Owlv2ForObjectDetection, Owlv2Processor
    processor = Owlv2Processor.from_pretrained(CFG["fallback_model_id"])
    model = Owlv2ForObjectDetection.from_pretrained(CFG["fallback_model_id"]).to(device).eval()
    used = CFG["fallback_model_id"]


def detect_gdino(image):
    text = ". ".join(CFG["prompts"]) + "."
    inputs = processor(images=image, text=text, return_tensors="pt").to(device)
    with torch.inference_mode():
        outputs = model(**inputs)
    sizes = [(image.height, image.width)]
    try:
        res = processor.post_process_grounded_object_detection(outputs, inputs.input_ids, threshold=CFG["box_threshold"],
                                                               text_threshold=CFG["text_threshold"], target_sizes=sizes)[0]
    except TypeError:
        res = processor.post_process_grounded_object_detection(outputs, inputs.input_ids, box_threshold=CFG["box_threshold"],
                                                               text_threshold=CFG["text_threshold"], target_sizes=sizes)[0]
    phrases = res.get("text_labels", res.get("labels"))
    return [(b.tolist(), float(s), str(p)) for b, s, p in zip(res["boxes"], res["scores"], phrases)]


def detect_owl(image):
    inputs = processor(text=[CFG["prompts"]], images=image, return_tensors="pt").to(device)
    with torch.inference_mode():
        outputs = model(**inputs)
    side = max(image.size)  # OWLv2 pads to a square
    res = processor.post_process_object_detection(outputs, threshold=CFG["box_threshold"], target_sizes=[(side, side)])[0]
    return [(b.tolist(), float(s), CFG["prompts"][int(l)]) for b, s, l in zip(res["boxes"], res["scores"], res["labels"])]


detect = detect_gdino if used == CFG["model_id"] else detect_owl
out, seconds, failed = {}, [], []
for k, photo in enumerate(photos):
    try:
        image = Image.open(os.path.join(root, os.path.basename(photo["work_file"]))).convert("RGB")
        start = time.time()
        found = detect(image)
        seconds.append(time.time() - start)
        scale = photo["scale"]
        out[photo["file_id"]] = [{"box": [round(v / scale, 1) for v in box], "score": round(score, 4), "phrase": phrase}
                                 for box, score, phrase in found]
        print(f"{k + 1}/{len(photos)} {photo['file_id']}: {len(found)} boxes", flush=True)
    except Exception as exc:  # one bad photo must not lose the others
        failed.append({"file_id": photo["file_id"], "reason": f"{type(exc).__name__}: {exc}"})
        print(f"{k + 1}/{len(photos)} {photo['file_id']}: FAILED {exc}", flush=True)

json.dump(out, open(os.path.join(WORK, "detections.json"), "w", encoding="utf-8"))
seconds.sort()
json.dump({"model_used": used, "load_note": load_note, "public_untuned": True, "label_source": "auto_draft", "config": CFG,
           "transformers": transformers.__version__, "torch": torch.__version__, "device": device,
           "gpu": torch.cuda.get_device_name(0) if device == "cuda" else None, "photos": len(photos), "done": len(out),
           "failed": failed, "seconds_median": seconds[len(seconds) // 2] if seconds else None},
          open(os.path.join(WORK, "run_info.json"), "w", encoding="utf-8"), indent=1)
print("done", len(out), "failed", len(failed))
