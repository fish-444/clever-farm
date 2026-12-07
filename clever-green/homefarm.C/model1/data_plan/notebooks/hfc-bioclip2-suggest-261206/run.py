"""BioCLIP 2 zero-shot genus suggestion (top 3) on test images. Kaggle only; nothing is installed on the owner's PC.

Inputs (all private, already on Kaggle): Mendeley original photos (test only), the iNaturalist held-out test split,
the owner's Alocasia canopy crops. Output: suggestions.csv + a count table. Every row is a PROPOSAL:
no threshold is applied or proposed here, and nothing in this table is used to register a plant.
Limits: the answer can only be one of LABELS (a closed list); Mendeley and iNaturalist images are whole photos,
not canopy crops; the owner's crops are all Alocasia, not split by session (zero-shot: nothing is trained here).
"""
import csv
import io
import subprocess
import sys
import tarfile
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

subprocess.run([sys.executable, "-m", "pip", "install", "-q", "open_clip_torch"], check=True)
import open_clip  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402

MODEL = "hf-hub:imageomics/bioclip-2"  # MIT (weights and code)
TEMPLATE = "a photo of {}."  # prompt wording is a choice of this notebook, not tuned
LABELS = ["Alocasia", "Colocasia", "Xanthosoma", "Caladium", "Philodendron", "Anthurium", "Monstera", "Syngonium",
          "Epipremnum", "Rhaphidophora", "Aglaonema", "Zamioculcas", "Spathiphyllum", "Dieffenbachia", "Ficus", "Dracaena",
          "Goeppertia", "Calathea", "Peperomia", "Chlorophytum", "Pilea", "Cryptanthus"]
MENDELEY_GENUS = {"aglaonema": "Aglaonema", "cryptanthus": "Cryptanthus", "devil's ivy": "Epipremnum",
                  "devil_s ivy": "Epipremnum", "heartleaf philodendron": "Philodendron", "n-joy pothos": "Epipremnum",
                  "njoy pothos": "Epipremnum", "rhaphidophora": "Rhaphidophora", "zz plant": "Zamioculcas"}
INPUT = Path("/kaggle/input")
OUT = Path("/kaggle/working")
BATCH = 64


def find(name):
    hits = sorted(INPUT.rglob(name))
    print(name, "->", [str(h) for h in hits][:3], flush=True)
    return hits


def images():
    """Yield (source, image_id, true_label, true_genus, bytes)."""
    for z_path in find("original_data.zip"):
        with zipfile.ZipFile(z_path) as z:
            for n in sorted(z.namelist()):
                if n.lower().endswith((".jpg", ".jpeg", ".png")):
                    cls = Path(n).parent.name
                    yield "mendeley", n, cls, MENDELEY_GENUS.get(cls.strip().lower(), cls), z.read(n)
    for manifest in find("manifest_inaturalist.csv"):
        with open(manifest, encoding="utf-8") as f:
            test = {r["photo_id"]: r for r in csv.DictReader(f) if r["split"] == "test"}
        for tar_path in sorted(manifest.parent.glob("photos_*.tar")):
            with tarfile.open(tar_path) as tar:
                for member in tar:
                    r = test.get(Path(member.name).stem)
                    if r:
                        label = r["taxon_name"] or r["query_taxon"]
                        yield ("inaturalist_test_captive" if r["captive"] == "True" else "inaturalist_test_wild",
                               r["photo_id"], label, (r["query_taxon"] or label).split()[0], tar.extractfile(member).read())
    # Kaggle unpacks dataset zips: the owner's crops are plain jpg files under a crops_448 folder
    for d in find("crops_448"):
        for p in sorted(d.rglob("*.jpg")):
            yield "owner_canopy_crop", p.stem, "Alocasia", "Alocasia", p.read_bytes()


device = "cuda" if torch.cuda.is_available() else "cpu"
model, _, preprocess = open_clip.create_model_and_transforms(MODEL)
tokenizer = open_clip.get_tokenizer(MODEL)
model = model.to(device).eval()
with torch.no_grad():
    text = model.encode_text(tokenizer([TEMPLATE.format(name) for name in LABELS]).to(device))
    text = text / text.norm(dim=-1, keepdim=True)
    scale = model.logit_scale.exp()

fields = ["source", "image_id", "true_label", "true_genus", "top1", "score1", "top2", "score2", "top3", "score3", "is_proposal"]
top1_counts, totals, unreadable = defaultdict(Counter), Counter(), 0
with open(OUT / "suggestions.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(fields)

    def flush(batch):
        with torch.no_grad():
            feats = model.encode_image(torch.stack([b[4] for b in batch]).to(device))
            feats = feats / feats.norm(dim=-1, keepdim=True)
            probs = (scale * feats @ text.T).softmax(dim=-1).cpu()
        for (source, image_id, label, genus, _), p in zip(batch, probs):
            score, idx = p.topk(3)
            names = [LABELS[i] for i in idx.tolist()]
            w.writerow([source, image_id, label, genus, *[v for pair in zip(names, [round(s, 4) for s in score.tolist()]) for v in pair], "true"])
            top1_counts[(source, genus)][names[0]] += 1
            totals[(source, genus)] += 1

    batch = []
    for source, image_id, label, genus, data in images():
        try:
            tensor = preprocess(Image.open(io.BytesIO(data)).convert("RGB"))
        except Exception:
            unreadable += 1
            continue
        batch.append((source, image_id, label, genus, tensor))
        if len(batch) == BATCH:
            flush(batch)
            batch = []
            if sum(totals.values()) % (BATCH * 20) == 0:
                print("images", sum(totals.values()), flush=True)
    if batch:
        flush(batch)

# counts only: how often each genus came first. No pass mark, no threshold.
with open(OUT / "top1_counts.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["source", "true_genus", "images", "top1_is_true_genus", "top1_is_alocasia", "most_common_top1"])
    for key in sorted(totals):
        c = top1_counts[key]
        w.writerow([*key, totals[key], c.get(key[1], 0), c.get("Alocasia", 0), "; ".join(f"{k} {v}" for k, v in c.most_common(3))])
print("device", device, "| images", sum(totals.values()), "| unreadable", unreadable)
assert sum(totals.values()) > 0, "no input images found under /kaggle/input"
