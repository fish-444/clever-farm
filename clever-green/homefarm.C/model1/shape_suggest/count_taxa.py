"""Phase 0: resolve iNaturalist taxon ids and count observations per taxon. Metadata only, no photo is downloaded.

Counts are OBSERVATIONS that hold at least one CC0 / CC BY photo (the API cannot count photos per licence);
the earlier foliage pull had about 1.2 such photos per observation. "cultivated" = captive=true.
Usage: python count_taxa.py   (fills empty inat_taxon_id in taxon_to_shape.csv, writes taxon_counts.csv)
"""
import csv
import time
from pathlib import Path

import requests

HERE = Path(__file__).parent
TABLE = HERE / "taxon_to_shape.csv"
API = "https://api.inaturalist.org/v1"
UA = {"User-Agent": "homefarm-shape-research (non-commercial, low volume)"}


def get(path, params):
    for attempt in range(5):
        r = requests.get(f"{API}/{path}", params=params, headers=UA, timeout=60)
        if r.status_code == 200:
            time.sleep(1.0)  # about one request per second
            return r.json()
        time.sleep(10 * (attempt + 1))
    r.raise_for_status()


def resolve(name):
    """Exact, active, plant name match only; None when not found (reported, never guessed)."""
    for t in get("taxa", {"q": name, "is_active": "true", "per_page": 30})["results"]:
        if t["name"] == name and t.get("iconic_taxon_name") == "Plantae":
            return t["id"]
    return None


def count(taxon_id, **extra):
    params = {"taxon_id": taxon_id, "photo_license": "cc0,cc-by", "photos": "true", "per_page": 0, **extra}
    return get("observations", params)["total_results"]


with open(TABLE, encoding="utf-8") as f:
    rows = list(csv.DictReader(f))
fields = list(rows[0])
out = []
for r in rows:
    if r["taxon"].startswith("("):
        continue
    if not r["inat_taxon_id"]:
        r["inat_taxon_id"] = str(resolve(r["taxon"]) or "")
    if not r["inat_taxon_id"]:
        print("NOT FOUND", r["taxon"], flush=True)
        continue
    all_obs, cultivated = count(r["inat_taxon_id"]), count(r["inat_taxon_id"], captive="true")
    out.append([r["taxon"], r["inat_taxon_id"], r["shape_key"], r["crop_group"], all_obs, cultivated])
    print(*out[-1], flush=True)

with open(TABLE, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    w.writerows(rows)
with open(HERE / "taxon_counts.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["taxon", "inat_taxon_id", "shape_key", "crop_group", "observations_cc0_ccby", "of_which_cultivated"])
    w.writerows(out)
