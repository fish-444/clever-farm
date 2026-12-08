"""Select usable Open Images "Houseplant" boxes (canopy = one whole plant, without the pot). Kaggle only.

Brief: Downloads/GEMINI_FLASH_BRIEF_OI_HOUSEPLANT_USABLE_SELECTION_2026-12-08.md.
The owner runs this in the Kaggle editor: set APPROVED = True, GEMINI_MODEL, MAX_CALLS and the two prices, and attach the
Kaggle Secret GEMINI_API_KEY (a CLI-pushed run cannot read secrets). No image is stored: each image is streamed, cropped in
memory and dropped; the only image written is the pilot review sheet (Kaggle output only). Gemini labels are proposals.
No threshold or keep rule is chosen beyond the brief; placeholder values are reported at the listed variants.
"""
import io
import json
import random
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests
from PIL import Image, ImageDraw

APPROVED = False          # the owner sets True
GEMINI_MODEL = ""         # the owner sets the current Flash model name
MAX_CALLS = 50            # pilot default (brief section 4)
PRICE_IN_PER_1M = 0.0     # USD per 1M input tokens, from the Gemini price page (owner); 0 = cost not estimated
PRICE_OUT_PER_1M = 0.0    # USD per 1M output tokens
PROMPT_VERSION = "v1-2026-12-08"
SEED = 0
MIN_SIDE_PX = [32, 64, 128]   # drop_small variants; 64 is the placeholder used for the label
MIN_HEIGHT_KEEP = [0.2, 0.3, 0.5]  # trimmed-box height share variants; 0.3 is the placeholder
SPLITS = ["train", "validation", "test"]
OUT = Path("/kaggle/working")
IMG_URL = "https://open-images-dataset.s3.amazonaws.com/{split}/{image_id}.jpg"  # images the boxes were drawn on
CLASS_URLS = ["https://storage.googleapis.com/openimages/v7/oidv7-class-descriptions-boxable.csv",
              "https://storage.googleapis.com/openimages/v5/class-descriptions-boxable.csv"]
BOX_URLS = {"train": "https://storage.googleapis.com/openimages/v6/oidv6-train-annotations-bbox.csv",
            "validation": "https://storage.googleapis.com/openimages/v5/validation-annotations-bbox.csv",
            "test": "https://storage.googleapis.com/openimages/v5/test-annotations-bbox.csv"}
META_URLS = {s: f"https://storage.googleapis.com/openimages/2018_04/{s}/{s}-images{'-boxable' if s == 'train' else ''}"
                f"-with-rotation.csv" for s in SPLITS}
PROMPT = """You see one red box on a photo and a crop of that box.
Classify what the red box contains. Answer JSON only:
{"label": "whole_plant_no_pot" | "whole_plant_with_pot" | "part_of_plant" | "several_plants" | "not_a_real_plant",
 "confidence": 0.0-1.0,
 "plant_box_without_pot": [ymin, xmin, ymax, xmax] or null,
 "note": "max 15 words"}
plant_box_without_pot: 0-1000, relative to the crop; only when label is whole_plant_with_pot.
Rules: "whole plant" = all leaves and stems of one plant are inside the box (small cut-offs are fine).
Artificial plants, drawings, prints and screens = not_a_real_plant."""
LABELS = ["whole_plant_no_pot", "whole_plant_with_pot", "part_of_plant", "several_plants", "not_a_real_plant"]


# ---------------------------------------------------------------- pure helpers (self-checked below)
def step_a_label(r, min_side=64):
    if r.IsDepiction == 1:
        return "drop_depiction"
    if r.IsGroupOf == 1:
        return "drop_group"
    if min(r.box_w_px, r.box_h_px) < min_side:
        return "drop_small"
    if r.IsInside == 1 or r.IsTruncated == 1:
        return "review"
    return "has_pot" if r.has_pot else "candidate"


def pot_cut(box, pots):
    """Houseplant box cut at the top of the overlapping Flowerpot (centre inside the box, largest overlap); None if none."""
    x0, x1, y0, y1 = box
    inside = [p for p in pots if x0 <= (p[0] + p[1]) / 2 <= x1 and y0 <= (p[2] + p[3]) / 2 <= y1]
    if not inside:
        return None
    p = max(inside, key=lambda p: max(0, min(x1, p[1]) - max(x0, p[0])) * max(0, min(y1, p[3]) - max(y0, p[2])))
    return (x0, x1, y0, max(y0, min(y1, p[2])))


def crop_region(box, w, h, margin=0.1):
    """Pixel crop (left, top, right, bottom) of a normalised box with a margin, clipped to the image."""
    x0, x1, y0, y1 = box
    mx, my = (x1 - x0) * margin, (y1 - y0) * margin
    return (max(0, round((x0 - mx) * w)), max(0, round((y0 - my) * h)),
            min(w, round((x1 + mx) * w)), min(h, round((y1 + my) * h)))


def crop_box_to_image(b1000, region, w, h):
    """Gemini [ymin, xmin, ymax, xmax] in 0-1000 of the crop -> normalised (x0, x1, y0, y1) of the whole image."""
    left, top, right, bottom = region
    ymin, xmin, ymax, xmax = (v / 1000 for v in b1000)
    cw, ch = right - left, bottom - top
    return ((left + xmin * cw) / w, (left + xmax * cw) / w, (top + ymin * ch) / h, (top + ymax * ch) / h)


def iou(a, b):
    ix = max(0, min(a[1], b[1]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[2], b[2]))
    inter = ix * iy
    union = (a[1] - a[0]) * (a[3] - a[2]) + (b[1] - b[0]) * (b[3] - b[2]) - inter
    return inter / union if union > 0 else 0.0


def check_trim(orig, trim, eps=1e-3):
    """Sanity check of a trimmed box: inside the original; returns (ok, reason, height share)."""
    if trim is None:
        return False, "no_box", 0.0
    if not (trim[0] < trim[1] and trim[2] < trim[3]):
        return False, "empty_box", 0.0
    if trim[0] < orig[0] - eps or trim[1] > orig[1] + eps or trim[2] < orig[2] - eps or trim[3] > orig[3] + eps:
        return False, "outside_original", 0.0
    return True, "", (trim[3] - trim[2]) / (orig[3] - orig[2])


class _R:  # tiny row stand-in for the self-check
    def __init__(self, **k):
        self.__dict__.update(k)


_base = dict(IsDepiction=0, IsGroupOf=0, IsInside=0, IsTruncated=0, box_w_px=200, box_h_px=300, has_pot=False)
assert step_a_label(_R(**{**_base, "IsDepiction": 1, "IsGroupOf": 1})) == "drop_depiction"
assert step_a_label(_R(**{**_base, "box_w_px": 40})) == "drop_small"
assert step_a_label(_R(**{**_base, "IsTruncated": 1, "has_pot": True})) == "review"
assert step_a_label(_R(**{**_base, "has_pot": True})) == "has_pot"
assert pot_cut((0.2, 0.8, 0.1, 0.9), [(0.3, 0.7, 0.6, 0.95)]) == (0.2, 0.8, 0.1, 0.6)
assert pot_cut((0.2, 0.8, 0.1, 0.9), [(0.0, 0.1, 0.0, 0.1)]) is None
_reg = crop_region((0.2, 0.6, 0.2, 0.6), 1000, 1000)
assert _reg == (160, 160, 640, 640)
assert all(abs(a - b) < 1e-9 for a, b in zip(crop_box_to_image([0, 0, 1000, 1000], _reg, 1000, 1000), (0.16, 0.64, 0.16, 0.64)))
assert check_trim((0.2, 0.8, 0.1, 0.9), (0.2, 0.8, 0.1, 0.5))[0] and not check_trim((0.2, 0.8, 0.1, 0.9), (0.1, 0.8, 0.1, 0.5))[0]
assert abs(iou((0, 1, 0, 1), (0, 1, 0, 0.5)) - 0.5) < 1e-9
print("self-check ok", flush=True)

if not APPROVED:
    raise SystemExit("APPROVED is False: set it to True in the Kaggle editor to run (brief section 1)")
assert GEMINI_MODEL, "set GEMINI_MODEL to the current Flash model name"

# ---------------------------------------------------------------- section 2: data
classes = None
for url in CLASS_URLS:
    try:
        classes = pd.read_csv(url, header=None, names=["mid", "name"])
        break
    except Exception as exc:  # noqa: BLE001
        print("class file failed", url, exc, flush=True)
mids = {n: classes.loc[classes.name == n, "mid"].iloc[0] for n in ("Houseplant", "Flowerpot")}
print("MIDs", mids, flush=True)

parts = []
for s in SPLITS:
    for chunk in pd.read_csv(BOX_URLS[s], chunksize=2_000_000):
        parts.append(chunk[chunk.LabelName.isin(mids.values())].assign(split=s))
boxes = pd.concat(parts, ignore_index=True)
hp_images = set(boxes.loc[boxes.LabelName == mids["Houseplant"], "ImageID"])
boxes = boxes[boxes.ImageID.isin(hp_images)].copy()
meta = pd.concat([pd.read_csv(META_URLS[s]) for s in SPLITS], ignore_index=True)
meta = meta[meta.ImageID.isin(hp_images)].drop_duplicates("ImageID").set_index("ImageID")

hp = boxes[boxes.LabelName == mids["Houseplant"]].sort_values(["ImageID", "XMin", "YMin", "XMax", "YMax"]).copy()
hp["box_id"] = hp.ImageID + "_" + hp.groupby("ImageID").cumcount().astype(str)
pots_by_image = {i: list(g[["XMin", "XMax", "YMin", "YMax"]].itertuples(index=False, name=None))
                 for i, g in boxes[boxes.LabelName == mids["Flowerpot"]].groupby("ImageID")}
counts = boxes.groupby(["ImageID", "LabelName"]).size().unstack(fill_value=0)
hp["n_houseplant_in_image"] = hp.ImageID.map(counts[mids["Houseplant"]])
hp["n_flowerpot_in_image"] = hp.ImageID.map(counts.get(mids["Flowerpot"], pd.Series(dtype=int))).fillna(0).astype(int)
hp["url"] = hp.ImageID.map(meta.OriginalURL)
hp["license"] = hp.ImageID.map(meta.License)
hp["author"] = hp.ImageID.map(meta.Author)
hp["pot_cut"] = [pot_cut((r.XMin, r.XMax, r.YMin, r.YMax), pots_by_image.get(r.ImageID, []))
                 for r in hp.itertuples()]
hp["has_pot"] = hp.pot_cut.notna()


def image_size(row):
    """Width and height from the first bytes of the image (no full download, nothing stored)."""
    url = IMG_URL.format(split=row[1], image_id=row[0])
    for rng in ("bytes=0-65535", None):
        try:
            r = requests.get(url, headers={"Range": rng} if rng else {}, timeout=60)
            return row[0], Image.open(io.BytesIO(r.content)).size
        except Exception:  # noqa: BLE001
            continue
    return row[0], (None, None)


with ThreadPoolExecutor(16) as pool:
    sizes = dict(pool.map(image_size, hp[["ImageID", "split"]].drop_duplicates().itertuples(index=False, name=None)))
hp["img_w"] = hp.ImageID.map(lambda i: sizes[i][0])
hp["img_h"] = hp.ImageID.map(lambda i: sizes[i][1])
print("images without a readable size", int(hp.img_w.isna().sum()), flush=True)
hp = hp[hp.img_w.notna()].copy()
hp["box_w_px"] = (hp.XMax - hp.XMin) * hp.img_w
hp["box_h_px"] = (hp.YMax - hp.YMin) * hp.img_h
hp.rename(columns={"ImageID": "image_id", "XMin": "xmin", "XMax": "xmax", "YMin": "ymin", "YMax": "ymax"}).to_csv(
    OUT / "oi_houseplant_boxes.csv", index=False,
    columns=["image_id", "split", "box_id", "xmin", "xmax", "ymin", "ymax", "IsOccluded", "IsTruncated", "IsGroupOf",
             "IsDepiction", "IsInside", "n_houseplant_in_image", "n_flowerpot_in_image", "url", "license", "author"])
summary = {"mids": mids, "boxes_per_split": hp.split.value_counts().to_dict(),
           "images_per_split": hp.drop_duplicates("ImageID").split.value_counts().to_dict()}

# ---------------------------------------------------------------- section 3: step A
hp["step_a_label"] = [step_a_label(r) for r in hp.itertuples()]
hp[["box_id", "step_a_label"]].to_csv(OUT / "step_a.csv", index=False)
summary["step_a"] = hp.step_a_label.value_counts().to_dict()
summary["step_a_min_side_variants"] = {m: pd.Series([step_a_label(r, m) for r in hp.itertuples()]).value_counts().to_dict()
                                       for m in MIN_SIDE_PX}
summary["has_pot_matches"] = int(hp.has_pot.sum())
print("step A", summary["step_a"], flush=True)

# ---------------------------------------------------------------- section 4: step B (Gemini)
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "google-genai"], check=True)
from google import genai  # noqa: E402
from google.genai import types  # noqa: E402
from kaggle_secrets import UserSecretsClient  # noqa: E402

client = genai.Client(api_key=UserSecretsClient().get_secret("GEMINI_API_KEY"))
cache = {}
for path in list(Path("/kaggle/input").rglob("gemini_cache.jsonl")) + [OUT / "gemini_cache.jsonl"]:
    if path.exists():  # an earlier version's output attached as input: a rerun does not pay twice
        for line in path.read_text().splitlines():
            rec = json.loads(line)
            cache[rec["box_id"]] = rec
print("cached answers", len(cache), flush=True)

to_b = hp[hp.step_a_label.isin(["candidate", "has_pot", "review"])]
order = to_b.sample(frac=1, random_state=SEED)  # pilot = the first MAX_CALLS boxes of a fixed shuffle
calls, tokens_in, tokens_out, sheet_items = 0, 0, 0, []


def ask(crop, overview):
    for attempt in range(6):
        try:
            return client.models.generate_content(
                model=GEMINI_MODEL, contents=[PROMPT, overview, crop],
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
        except Exception as exc:  # noqa: BLE001
            if attempt == 5 or not re.search(r"429|RESOURCE_EXHAUSTED|503|UNAVAILABLE", str(exc)):
                raise
            wait = 2 ** attempt * 5
            print("rate limited, waiting", wait, "s", flush=True)
            __import__("time").sleep(wait)


rows_b = []
for r in order.itertuples():
    if r.box_id not in cache and calls >= MAX_CALLS:
        continue
    orig = (r.XMin, r.XMax, r.YMin, r.YMax)
    img = None
    if r.box_id not in cache or len(sheet_items) < MAX_CALLS:
        try:
            img = Image.open(io.BytesIO(requests.get(IMG_URL.format(split=r.split, image_id=r.ImageID), timeout=60).content))
            img = img.convert("RGB")
        except Exception as exc:  # noqa: BLE001
            rows_b.append({"box_id": r.box_id, "check_result": f"drop_check:image_unreadable {exc}"[:120]})
            continue
    w, h = int(r.img_w), int(r.img_h)
    region = crop_region(orig, w, h)
    if r.box_id in cache:
        rec = cache[r.box_id]
    else:
        crop = img.crop(region)
        crop.thumbnail((768, 768))
        overview = img.copy()
        ImageDraw.Draw(overview).rectangle([orig[0] * w, orig[2] * h, orig[1] * w, orig[3] * h], outline="red", width=6)
        overview.thumbnail((512, 512))
        resp = ask(crop, overview)
        calls += 1
        um = resp.usage_metadata
        tokens_in += um.prompt_token_count or 0
        tokens_out += um.candidates_token_count or 0
        rec = {"box_id": r.box_id, "raw": resp.text}
        cache[r.box_id] = rec
        with open(OUT / "gemini_cache.jsonl", "a") as f:
            f.write(json.dumps(rec) + "\n")
    try:
        ans = json.loads(rec["raw"])
        assert ans.get("label") in LABELS
    except Exception:  # noqa: BLE001
        rows_b.append({"box_id": r.box_id, "check_result": "drop_check:json", "source": "gemini_proposal"})
        continue
    trim_g = None
    if ans["label"] == "whole_plant_with_pot" and ans.get("plant_box_without_pot"):
        trim_g = crop_box_to_image(ans["plant_box_without_pot"], region, w, h)
    trim_p = r.pot_cut if ans["label"] == "whole_plant_with_pot" else None
    ok_g, why_g, share_g = check_trim(orig, trim_g)
    ok_p, why_p, share_p = check_trim(orig, trim_p)
    keep = {"whole_plant_no_pot": "keep", "whole_plant_with_pot": "keep_trimmed"}.get(ans["label"], "drop")
    rows_b.append({
        "box_id": r.box_id, "image_id": r.ImageID, "gemini_label": ans["label"], "confidence": ans.get("confidence"),
        "box_gemini_trim": json.dumps(trim_g), "box_pot_cut": json.dumps(trim_p),
        "iou_trim": round(iou(trim_g, trim_p), 4) if trim_g and trim_p else None,
        "check_gemini_trim": "ok" if ok_g else why_g, "check_pot_cut": "ok" if ok_p else why_p,
        "height_share_gemini_trim": round(share_g, 4), "height_share_pot_cut": round(share_p, 4),
        "check_result": "ok" if keep != "keep_trimmed" or ok_g or ok_p else f"drop_check:{why_g}/{why_p}",
        "keep_type": keep, "note": ans.get("note", ""), "source": "gemini_proposal", "model": GEMINI_MODEL,
        "prompt_version": PROMPT_VERSION, "url": r.url, "license": r.license, "author": r.author,
        "orig": json.dumps(orig)})
    if img is not None and len(sheet_items) < MAX_CALLS:
        sheet_items.append((img, orig, trim_g, trim_p, ans["label"], r.box_id))

step_b = pd.DataFrame(rows_b)
step_b.to_csv(OUT / "step_b.csv", index=False)

# selected_canopy: keep rows once; keep_trimmed rows once per trim method that passed the check (owner picks the method)
sel = []
for r in step_b.itertuples():
    if getattr(r, "keep_type", "drop") == "keep":
        sel.append((r, json.loads(r.orig), "keep", "none"))
    elif getattr(r, "keep_type", "drop") == "keep_trimmed":
        for method, col, chk in (("gemini", r.box_gemini_trim, r.check_gemini_trim),
                                 ("pot_cut", r.box_pot_cut, r.check_pot_cut)):
            if chk == "ok":
                sel.append((r, json.loads(col), "keep_trimmed", method))
pd.DataFrame([{"image_id": r.image_id, "url": r.url, "license": r.license, "author": r.author,
               "xmin": b[0], "xmax": b[1], "ymin": b[2], "ymax": b[3], "keep_type": k, "trim_method": m,
               "commercial_ok": "unknown"} for r, b, k, m in sel]).to_csv(OUT / "selected_canopy.csv", index=False)

# ---------------------------------------------------------------- section 5: pilot review sheet (Kaggle output only)
if sheet_items:
    cols, cw, chh = 5, 360, 400
    sheet = Image.new("RGB", (cols * cw, ((len(sheet_items) + cols - 1) // cols) * chh), "white")
    draw = ImageDraw.Draw(sheet)
    for n, (img, orig, tg, tp, label, box_id) in enumerate(sheet_items):
        w, h = img.size
        d = ImageDraw.Draw(img)
        for b, colour in ((orig, "red"), (tg, "lime"), (tp, "blue")):
            if b:
                d.rectangle([b[0] * w, b[2] * h, b[1] * w, b[3] * h], outline=colour, width=max(3, w // 150))
        img.thumbnail((cw - 10, chh - 50))
        x, y = (n % cols) * cw, (n // cols) * chh
        sheet.paste(img, (x + 5, y + 5))
        draw.text((x + 5, y + chh - 42), f"{n + 1:02d} {box_id}", fill="black")
        draw.text((x + 5, y + chh - 26), f"{label}  red=orig green=gemini blue=pot_cut", fill="black")
    sheet.save(OUT / "pilot_review_sheet.jpg", quality=85)

ok_rows = step_b[step_b.get("gemini_label").notna()] if "gemini_label" in step_b else step_b.iloc[0:0]
summary.update({
    "step_b_calls_this_run": calls, "step_b_cached_total": len(cache), "boxes_sent_to_step_b": int(len(to_b)),
    "gemini_labels": ok_rows.gemini_label.value_counts().to_dict() if len(ok_rows) else {},
    "trim_disagree_iou_lt_0_7": int((ok_rows.iou_trim < 0.7).sum()) if len(ok_rows) else 0,
    "trim_both_present": int(ok_rows.iou_trim.notna().sum()) if len(ok_rows) else 0,
    "check_failures": step_b.check_result.str.startswith("drop_check").sum().item() if len(step_b) else 0,
    "height_share_variants": {str(t): {m: int((ok_rows[f"height_share_{m}"] >= t).sum()) for m in ("gemini_trim", "pot_cut")}
                              for t in MIN_HEIGHT_KEEP} if len(ok_rows) else {},
    "tokens_in": tokens_in, "tokens_out": tokens_out,
    "cost_usd_this_run": round(tokens_in / 1e6 * PRICE_IN_PER_1M + tokens_out / 1e6 * PRICE_OUT_PER_1M, 4),
    "est_calls_full_run": int(len(to_b)),
    "est_cost_usd_full_run": round((tokens_in / max(calls, 1) * PRICE_IN_PER_1M + tokens_out / max(calls, 1)
                                    * PRICE_OUT_PER_1M) / 1e6 * len(to_b), 2) if calls else None,
    "model": GEMINI_MODEL, "prompt_version": PROMPT_VERSION})
(OUT / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
print(json.dumps({k: summary[k] for k in ("step_a", "gemini_labels", "step_b_calls_this_run", "cost_usd_this_run",
                                          "est_calls_full_run", "est_cost_usd_full_run")}, default=str), flush=True)
