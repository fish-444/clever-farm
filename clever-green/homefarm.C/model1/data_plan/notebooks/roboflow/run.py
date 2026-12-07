"""Roboflow Universe "Houseplants Image Detection" v1 -> private Kaggle kernel output. TEST ONLY.

Owner decision 2026-12-06 (USE_DECISION.md): never used in training, never forked, never re-published;
commercial_ok = false (stock-site and shop images found, RF_PROVENANCE.md).
The key comes from Kaggle Secrets at run time. It is never printed: errors show only a status code or an exception type,
because Roboflow URLs carry the key.
"""
import csv
import io
import json
import time
import zipfile
from collections import Counter
from pathlib import Path

import requests
from kaggle_secrets import UserSecretsClient

WORKSPACE = "houseplants-dataset-for-bibitunggulid-bangkit-2023"
PROJECT = "houseplants-image-detection"
VERSION = 1
SECRET_LABELS = ["ROBOFLOW_API_KEY_1", "ROBOFLOW_API_KEY_2", "ROBOFLOW_API_KEY"]
URL = f"https://universe.roboflow.com/{WORKSPACE}/{PROJECT}"
CREDIT = (f"Houseplants Image Detection v{VERSION}, Roboflow Universe workspace {WORKSPACE}, declared CC BY 4.0 "
          "(self-declared; a 30-image check found stock-site and shop images)")
OUT = Path("/kaggle/working/roboflow_houseplants")
OUT.mkdir(parents=True, exist_ok=True)


def export_link(key):
    """Signed zip link of the COCO export, or None. Never raises with the URL in the message."""
    for _ in range(30):
        try:
            r = requests.get(f"https://api.roboflow.com/{WORKSPACE}/{PROJECT}/{VERSION}/coco", params={"api_key": key}, timeout=60)
        except requests.RequestException as exc:
            print("request failed:", type(exc).__name__)
            return None
        if r.status_code != 200:
            print("status", r.status_code)
            return None
        link = (r.json().get("export") or {}).get("link")
        if link:
            return link
        time.sleep(10)  # export still being generated
    return None


secrets, link = UserSecretsClient(), None
for label in SECRET_LABELS:
    try:
        key = secrets.get_secret(label)
    except Exception as exc:  # label not attached to this notebook
        print(label, "not available:", type(exc).__name__)
        continue
    link = export_link(key)
    del key
    print(label, "->", "export link ok" if link else "no export")
    if link:
        break
assert link, "no working Roboflow key in Kaggle Secrets for this notebook"

try:
    data = requests.get(link, timeout=600).content
except requests.RequestException as exc:
    raise SystemExit(f"zip download failed: {type(exc).__name__}")
del link
(OUT / "houseplants_v1_coco.zip").write_bytes(data)

images, classes = 0, Counter()
with zipfile.ZipFile(io.BytesIO(data)) as z, open(OUT / "attribution_roboflow_houseplants.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["image_id", "source_url", "licence", "author", "attribution_text", "commercial_ok", "role", "roboflow_split", "class_names"])
    for name in sorted(n for n in z.namelist() if n.endswith("_annotations.coco.json")):
        coco = json.loads(z.read(name))
        cats = {c["id"]: c["name"] for c in coco["categories"]}
        per_image = {}
        for a in coco["annotations"]:
            per_image.setdefault(a["image_id"], []).append(cats[a["category_id"]])
        for im in coco["images"]:
            names = sorted(set(per_image.get(im["id"], [])))
            classes.update(names)
            images += 1
            w.writerow([im["file_name"], URL, "CC BY 4.0 (declared)", WORKSPACE, CREDIT, "false", "test_only",
                        name.split("/")[0], "; ".join(names)])
print("zip MB", round(len(data) / 1e6, 1), "| images", images, "| classes", len(classes))
print(dict(classes.most_common()))
# shortcut: version 1 may hold augmented copies of the 2,077 source images; de-duplicate by the source name
# (text before ".rf.") before reporting any result on this set.
