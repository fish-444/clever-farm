"""Mendeley "Indoor Plant Varieties" original photos (CC BY 4.0, doi:10.17632/ct79299k27.1), stored only on Kaggle.

Role: held-out TEST for the not_alocasia side; never used in training (owner decision O-MD-1, 2026-12-06).
Only "Orginal Data.zip" (0.77 GB, 1,172 photos, 7 classes); the 4.26 GB augmented zip is not fetched. No secrets.
The zip is kept as one file (not unpacked) so the output stays a few files.
"""
import csv
import hashlib
import zipfile
from pathlib import Path

import requests

APPROVED = True  # standing Kaggle approval from the owner (2026-12-06)
ZIP_URL = "https://data.mendeley.com/public-files/datasets/ct79299k27/files/be73f0a3-d478-4df1-b9d5-513e5879a8ef/file_downloaded"
EXPECTED_BYTES = 765_167_460
EXPECTED_SHA256 = "c6e3839666e344ca4bb72fa9b09f36605fe8f972c088f0bba72c5dbe06bde2df"  # from the Mendeley public API, 2026-12-06
CREDIT = ("Mamun, S. B., Nirob, M. A. S., Ahad, M. T., Akter, M., Saha, P., Assaduzzaman, M. (2024). Indoor Plant Varieties for "
          "Computer Vision Applications: A Diverse Image Dataset. Mendeley Data, V1, doi:10.17632/ct79299k27.1, CC BY 4.0")

assert APPROVED
OUT = Path("/kaggle/working/mendeley_indoor_plants")
OUT.mkdir(parents=True, exist_ok=True)
zip_path = OUT / "original_data.zip"
digest = hashlib.sha256()
with requests.get(ZIP_URL, stream=True, timeout=120, headers={"User-Agent": "homefarm-foliage-research"}) as r:
    r.raise_for_status()
    with open(zip_path, "wb") as f:
        for block in r.iter_content(1 << 20):
            f.write(block)
            digest.update(block)
assert zip_path.stat().st_size == EXPECTED_BYTES, f"size differs: {zip_path.stat().st_size}"
assert digest.hexdigest() == EXPECTED_SHA256, "sha256 differs from the dataset page: stop and check"

with zipfile.ZipFile(zip_path) as z:
    names = sorted(n for n in z.namelist() if n.lower().endswith((".jpg", ".jpeg", ".png")))
classes = {}
with open(OUT / "attribution_mendeley_indoor_plants.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["image_id", "source_url", "licence", "author", "attribution_text", "commercial_ok", "class_name", "role"])
    for n in names:
        class_name = Path(n).parent.name
        classes[class_name] = classes.get(class_name, 0) + 1
        w.writerow([n, "https://data.mendeley.com/datasets/ct79299k27/1", "CC BY 4.0", "Mamun et al. 2024", CREDIT,
                    "true", class_name, "test_only"])
print("images", len(names), "| classes", classes)
