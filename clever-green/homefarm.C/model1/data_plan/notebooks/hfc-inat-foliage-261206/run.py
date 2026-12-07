"""iNaturalist CC0 / CC BY foliage photos, stored only on Kaggle (private kernel output). No secrets.

Owner decisions (USE_DECISION.md, 2026-12-06): non-commercial use, training + held-out test, only cc0 / cc-by photos.
Wild and cultivated photos are both fetched; `captive` stays a column so the owner can choose later.
Local dry run (no photos): INAT_TAXA="Pilea peperomioides" INAT_DRY=1 INAT_OUT=<temp folder> python run.py
"""
import csv
import hashlib
import io
import os
import tarfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

APPROVED = True  # standing Kaggle approval from the owner (2026-12-06)
DRY = os.environ.get("INAT_DRY") == "1"
OUT = Path(os.environ.get("INAT_OUT", "/kaggle/working/inaturalist_foliage"))
PHOTO_SIZE = "medium"  # 500 px, ~0.17 MB; enough for frozen-feature probes, can be re-fetched larger from the manifest
ALLOWED = {"cc0", "cc-by"}
COMMERCIAL_OK = "false"
COMMERCIAL_NOTE = ("iNaturalist Terms of Use reportedly forbid using iNaturalist data to train models for commercial purposes "
                   "(quoted on forum.inaturalist.org topic 66140 post 153; terms page not readable automatically, 2026-12-06)")
TEST_SHARE_OF_5 = 1  # proposed, not tuned: observers whose hash falls in 1 of 5 buckets are the held-out test set
SHARD = 8000
SIZE_CAP_GB = 17
TAXA = {  # taxon ids resolved 2026-12-06 via /v1/taxa (all Plantae, exact name match)
    "Alocasia": 69234, "Colocasia": 122839, "Xanthosoma": 141449, "Caladium": 141506, "Philodendron": 69807,
    "Anthurium": 49181, "Monstera": 122522, "Syngonium": 143209, "Epipremnum": 69226, "Aglaonema": 141512,
    "Zamioculcas": 367278, "Spathiphyllum": 206271, "Dieffenbachia": 147272, "Ficus elastica": 126507,
    "Ficus lyrata": 201458, "Dracaena": 124826, "Goeppertia": 846898, "Calathea": 68039, "Peperomia": 123622,
    "Chlorophytum comosum": 322492, "Pilea peperomioides": 125439,
}
if os.environ.get("INAT_TAXA"):
    TAXA = {k: v for k, v in TAXA.items() if k in os.environ["INAT_TAXA"].split(",")}
API = "https://api.inaturalist.org/v1/observations"
UA = {"User-Agent": "homefarm-foliage-research (non-commercial, low volume)"}


def photo_ok(photo: dict) -> bool:
    """Per PHOTO, not per observation: an observation matched by photo_license can still hold NC photos."""
    return (photo.get("license_code") or "").lower() in ALLOWED


def split_of(observer: str) -> str:
    """By observer, so no observer (and so no observation or photo) is in both sets."""
    return "test" if int(hashlib.sha1(observer.encode("utf-8")).hexdigest(), 16) % 5 < TEST_SHARE_OF_5 else "train"


assert photo_ok({"license_code": "cc-by"}) and photo_ok({"license_code": "CC0"})
assert not photo_ok({"license_code": "cc-by-nc"}) and not photo_ok({"license_code": None}) and not photo_ok({})
assert split_of("someone") == split_of("someone") and {split_of(str(i)) for i in range(200)} == {"train", "test"}

OUT.mkdir(parents=True, exist_ok=True)


def get(params):
    for attempt in range(5):
        r = requests.get(API, params=params, headers=UA, timeout=60)
        if r.status_code == 200:
            return r.json()
        time.sleep(10 * (attempt + 1))  # 429 / 5xx: wait and retry
    r.raise_for_status()
    raise RuntimeError(f"iNaturalist API kept failing: {r.status_code}")


rows, seen, requests_made = [], set(), 0
for name, taxon_id in TAXA.items():
    id_above = 0
    while True:  # id_above paging: no 10,000-result limit; about one request per second
        data = get({"taxon_id": taxon_id, "photo_license": "cc0,cc-by", "photos": "true", "per_page": 200,
                    "order_by": "id", "order": "asc", "id_above": id_above})
        requests_made += 1
        assert requests_made < 5000, "stay well under the 10,000 requests/day guidance"
        results = data["results"]
        if not results:
            break
        for ob in results:
            taxon = ob.get("taxon") or {}
            observer = (ob.get("user") or {}).get("login") or f"user-{(ob.get('user') or {}).get('id')}"
            for position, ph in enumerate(ob.get("photos", [])):
                if not photo_ok(ph) or ph["id"] in seen or not ph.get("url"):
                    continue
                seen.add(ph["id"])  # a photo can come back under a genus and under its species: keep one row
                rows.append({
                    "photo_id": ph["id"], "observation_id": ob["id"], "observation_uuid": ob.get("uuid"),
                    "query_taxon": name, "taxon_id": taxon.get("id"), "taxon_name": taxon.get("name"), "rank": taxon.get("rank"),
                    "licence": ph["license_code"].lower(), "observer_login": observer, "captive": ob.get("captive"),
                    "quality_grade": ob.get("quality_grade"), "position": position,
                    "extension": ph["url"].rsplit(".", 1)[-1].split("?")[0], "split": split_of(observer),
                    "source_url": f"https://www.inaturalist.org/photos/{ph['id']}", "attribution_text": ph.get("attribution"),
                    "commercial_ok": COMMERCIAL_OK,
                })
        id_above = results[-1]["id"]
        time.sleep(1.0)
    print(name, "| photos so far", len(rows), flush=True)

assert rows, "no photos listed"
with open(OUT / "manifest_inaturalist.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
with open(OUT / "attribution_inaturalist.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["image_id", "source_url", "licence", "author", "attribution_text", "commercial_ok", "commercial_note"])
    w.writerows([r["photo_id"], r["source_url"], r["licence"], r["observer_login"], r["attribution_text"],
                 COMMERCIAL_OK, COMMERCIAL_NOTE] for r in rows)
counts = Counter((r["query_taxon"], str(r["captive"]), r["split"]) for r in rows)
with open(OUT / "counts_inaturalist.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["query_taxon", "captive", "split", "photos"])
    w.writerows([*k, v] for k, v in sorted(counts.items()))
observers = {r["observer_login"]: r["split"] for r in rows}
estimate_gb = len(rows) * 0.17 / 1000
print("photos", len(rows), "| observers", len(observers), "| test observers", sum(v == "test" for v in observers.values()),
      "| test photos", sum(r["split"] == "test" for r in rows), "| captive photos", sum(r["captive"] is True for r in rows),
      "| requests", requests_made, "| estimated GB", round(estimate_gb, 1))
assert estimate_gb < SIZE_CAP_GB, "estimate over the size cap: stop and ask"

if DRY or not APPROVED:
    raise SystemExit("manifest written, no photo fetched")


# ---- photos from the open-data S3 bucket (not from the API hosts), into tar shards
def fetch(r):
    url = f"https://inaturalist-open-data.s3.amazonaws.com/photos/{r['photo_id']}/{PHOTO_SIZE}.{r['extension']}"
    try:
        resp = requests.get(url, headers=UA, timeout=60)
        return r, (resp.content if resp.status_code == 200 else None), resp.status_code
    except requests.RequestException as exc:
        return r, None, str(exc)


failed, written = [], 0
with ThreadPoolExecutor(8) as pool:
    for n in range(0, len(rows), SHARD):
        with tarfile.open(OUT / f"photos_{n // SHARD:03d}.tar", "w") as tar:
            for r, data, status in pool.map(fetch, rows[n:n + SHARD]):
                if data is None:
                    failed.append(f"{r['photo_id']},{status}")
                    continue
                info = tarfile.TarInfo(f"photos/{r['photo_id']}.{r['extension']}")
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
                written += len(data)
        print("shard", n // SHARD, "| GB so far", round(written / 1e9, 2), flush=True)
        assert written / 1e9 < SIZE_CAP_GB, "size cap reached"
(OUT / "failed.csv").write_text("photo_id,status\n" + "\n".join(failed))
print("done | photos", len(rows) - len(failed), "| failed", len(failed), "| GB", round(written / 1e9, 2))
