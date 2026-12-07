"""Plant-mask proposals, the labelling sample and the owner's page (plant-state prompt 2026-11-26, phase S1).

  python -m phone_analysis.plant_mask propose   # union of each canopy's own v2 leaf masks -> data/proposals/<name>/
  python -m phone_analysis.plant_mask sample    # the 64 random canopies -> runs/<run_id>/sample_random.json
  python -m phone_analysis.plant_mask page      # data/labels/plant_state/page/ (index.html + data.js)

The plant mask is a SHAPE mask (decision C37): the union of the leaf masks that belong to the canopy. No colour
rule makes or trims it. Proposals are never human truth; the owner's answers are written only by the page, into
data/labels/plant_mask/human/ and data/labels/plant_state/human/. `resolve` turns a saved mask answer into pixels.
"""

import csv
import hashlib
import json
import random
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from phone_analysis import common, masks
from phone_analysis.foliage_draft import leaf_instances
from phone_analysis.foliage_draft.run import write_new

CONFIG = common.REPO_ROOT / "config" / "plant_state.json"
PAGE = common.REPO_ROOT / "phone_analysis" / "plant_state_page.html"


def load(path: Path = CONFIG) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def group_answers(folder: Path) -> dict:
    """{crop_id: canopy_group} from the owner's group answers (single files or list files; the later saved_at wins)."""
    best = {}
    for path in sorted(folder.glob("*.json")):
        doc = _json(path)
        for a in doc if isinstance(doc, list) else [doc]:
            if a.get("crop_id") and str(a.get("saved_at") or "") >= str(best.get(a["crop_id"], {}).get("saved_at") or ""):
                best[a["crop_id"]] = a
    return {k: a["canopy_group"] for k, a in best.items() if a.get("canopy_group")}


def read_crops(cfg: dict) -> list[dict]:
    with open(common.REPO_ROOT / cfg["sources"]["crops_dir"] / "crops.csv", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def crop_rect(row: dict) -> list[int]:
    return [int(row[k]) for k in ("crop_x1", "crop_y1", "crop_x2", "crop_y2")]


def own_parts(canopy_id: str, canopies: list[dict], leaves: list[dict]) -> list[dict]:
    """The leaf masks owned by one canopy: [{"leaf_id", "polygons", "flags"}], photo pixels. Empty masks are skipped."""
    return [{"leaf_id": leaf["leaf_id"], "polygons": leaf["polygons"], "flags": leaf.get("flags", [])}
            for leaf in leaves if leaf.get("polygons") and leaf_instances.owner_canopy(leaf["box"], canopies) == canopy_id]


def other_parts(canopy_id: str, canopies: list[dict], leaves: list[dict], crop: list[int]) -> list[dict]:
    """The leaf masks the canopy does NOT own whose box overlaps its crop: [{"leaf_id", "polygons"}], photo pixels.
    The page offers them for merging when the ownership rule gave a leaf of this plant to a neighbour (or to nobody)."""
    return [{"leaf_id": leaf["leaf_id"], "polygons": leaf["polygons"]} for leaf in leaves
            if leaf.get("polygons") and leaf_instances.owner_canopy(leaf["box"], canopies) != canopy_id
            and leaf["box"][0] < crop[2] and leaf["box"][2] > crop[0] and leaf["box"][1] < crop[3] and leaf["box"][3] > crop[1]]


def union_mask(parts: list[dict], crop: list[int], removed=(), added=(), subtracted=()) -> np.ndarray:
    """Boolean mask of the crop: (kept parts U added polygons) minus subtracted polygons. All polygons in photo pixels."""
    size = (crop[2] - crop[0], crop[3] - crop[1])

    def fill(polygons):
        return masks.polygons_to_mask([[[x - crop[0], y - crop[1]] for x, y in p] for p in polygons], size)

    kept = [p for part in parts if part["leaf_id"] not in set(removed) for p in part["polygons"]]
    mask = fill(kept + list(added))
    return mask & ~fill(list(subtracted)) if subtracted else mask


def resolve(answer: dict, proposal: dict) -> np.ndarray | None:
    """The approved plant mask of a saved answer as a boolean crop (None for `rejected`).

    The answer holds the owner's edits, not pixels: parts switched off, polygons added, other leaf masks of the
    photo merged in (`merged_parts`, counted like added polygons), polygons cut out (crop pixels). The proposal must be the one the page showed (sha256 of its parts)."""
    if answer["verdict"] == "rejected":
        return None
    if answer["proposal_sha256"] != proposal["parts_sha256"]:
        raise ValueError(f"{answer['crop_id']}: the proposal changed after the owner answered")
    crop = proposal["crop"]
    shift = lambda polygons: [[[x + crop[0], y + crop[1]] for x, y in p] for p in polygons]
    return union_mask(proposal["parts"], crop, answer.get("removed_parts", []), shift(answer.get("added", []) + [p for m in answer.get("merged_parts", []) for p in m["polygons"]]),
                      shift(answer.get("subtracted", [])))


def read_answers(folder: Path, task: str) -> dict:
    """{crop_id: answer} of one human/ folder (one file per crop, or downloaded list files). For the same crop the
    later saved_at wins; an answer marked `cleared` removes the crop."""
    best = {}
    for path in sorted(Path(folder).glob("*.json")):
        doc = _json(path)
        for a in doc if isinstance(doc, list) else [doc]:
            if a.get("task") == task and a.get("crop_id") and str(a.get("saved_at") or "") >= str(best.get(a["crop_id"], {}).get("saved_at") or ""):
                best[a["crop_id"]] = a
    return {k: a for k, a in best.items() if not a.get("cleared")}


def parts_sha256(parts: list[dict]) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def eligible(cfg: dict) -> tuple[list[dict], dict]:
    """Canopies with an owner group in `sample.groups`. -> (crop rows + group + date, counts)."""
    groups = group_answers(common.REPO_ROOT / cfg["sources"]["canopy_group_answers"])
    dates = {p["file_id"]: (p["exif_datetime"] or "none")[:10].replace(":", "-") for p in _json(common.REPO_ROOT / cfg["sources"]["photos_json"])["photos"]}
    rows = read_crops(cfg)
    out = [{**r, "group": groups[r["crop_id"]], "date": dates[r["photo_id"]]} for r in rows if groups.get(r["crop_id"]) in cfg["sample"]["groups"]]
    return out, {"crops": len(rows), "with_group": len(out), "group_unknown": sum(groups.get(r["crop_id"]) == "unknown" for r in rows),
                 "group_not_answered": sum(r["crop_id"] not in groups for r in rows)}


def propose(cfg: dict) -> None:
    pm = cfg["plant_mask"]
    out = common.REPO_ROOT / pm["out_dir"]
    rdir = common.REPO_ROOT / "runs" / cfg["run_id"]
    rows, counts = eligible(cfg)
    write_new(rdir / "CONTRACT.md", contract_text(cfg, counts), text=True)  # before anything is computed
    canopies = _json(common.REPO_ROOT / cfg["sources"]["canopy_boxes_json"])["photos"]
    by_photo = defaultdict(list)
    for r in rows:
        by_photo[r["photo_id"]].append(r)
    summary = []
    for fid, items in sorted(by_photo.items()):
        leaves = _json(common.REPO_ROOT / cfg["sources"]["leaf_masks_dir"] / f"{fid}.json")["leaves"]
        for r in items:
            parts = own_parts(r["canopy_id"], canopies[fid]["canopies"], leaves)
            crop = crop_rect(r)
            mask = union_mask(parts, crop)
            doc = {"schema": "plant-mask-proposal-1", "proposal": pm["proposal_name"], "label_source": "auto_proposal", "crop_id": r["crop_id"],
                   "photo_id": fid, "canopy_id": r["canopy_id"], "canopy_box_source": r["box_source"], "coordinates": "original photo pixels",
                   "crop": crop, "method": "union of the v2 leaf masks owned by the canopy; no colour rule; no clean-up on the union; petioles excluded",
                   "leaf_masks": f"{cfg['sources']['leaf_masks_dir']}/{fid}.json", "parts": parts, "parts_sha256": parts_sha256(parts),
                   "area_px": int(mask.sum()), "area_share_of_crop": round(float(mask.mean()), 4)}
            write_new(out / f"{r['crop_id']}.json", doc)
            summary.append({"crop_id": r["crop_id"], "group": r["group"], "leaves": len(parts), "area_share_of_crop": doc["area_share_of_crop"]})
    empty = [s["crop_id"] for s in summary if s["leaves"] == 0]
    result = {**counts, "proposals": len(summary), "no_owned_leaf": len(empty), "leaves_per_canopy": dict(sorted(Counter(min(s["leaves"], 10) for s in summary).items())),
              "by_group": dict(Counter(s["group"] for s in summary if s["leaves"]))}
    write_new(out / "summary.json", {**result, "no_owned_leaf_list": empty, "canopies": summary})
    print(json.dumps({"tool": "plant_mask.propose", **result}))


def allocate(sizes: dict, n: int) -> dict:
    """Places per stratum: one each first (largest strata first when n is short), the rest by largest remainder."""
    order = sorted(sizes, key=lambda k: (-sizes[k], k))
    take = {k: 0 for k in sizes}
    for k in order[:n]:
        take[k] = 1
    left, total = n - sum(take.values()), sum(sizes.values())
    if left > 0:
        quota = {k: left * sizes[k] / total for k in order}
        for k in order:
            take[k] += int(quota[k])
        for k in sorted(order, key=lambda k: (-(quota[k] - int(quota[k])), -sizes[k], k))[:n - sum(take.values())]:
            take[k] += 1
    return take


def draw_sample(rows: list[dict], sc: dict) -> list[dict]:
    """The random part of the sample. rows: eligible canopies that have a proposal with at least one leaf."""
    rng = random.Random(sc["seed"])
    per_photo, chosen = Counter(), []
    for group in sc["groups"]:
        pool = defaultdict(list)
        for r in sorted(rows, key=lambda r: r["crop_id"]):
            if r["group"] == group:
                pool[r["date"]].append(r)
        for items in pool.values():
            rng.shuffle(items)
        take = allocate({d: len(v) for d, v in pool.items()}, sc["random_per_group"])
        got = 0

        def pull(date, want):
            n = 0
            while n < want and pool[date]:
                r = pool[date].pop()
                if per_photo[r["photo_id"]] < sc["max_canopies_per_photo"]:
                    per_photo[r["photo_id"]] += 1
                    chosen.append({"crop_id": r["crop_id"], "photo_id": r["photo_id"], "group": group, "date": date})
                    n += 1
            return n

        for date in sorted(take):
            got += pull(date, take[date])
        while got < sc["random_per_group"]:  # a stratum ran out: its places go to the largest strata that still have canopies
            date = max(pool, key=lambda d: (len(pool[d]), d))
            if not pool[date]:
                break
            got += pull(date, 1)
    return chosen


def with_proposal(cfg: dict) -> list[dict]:
    rows, _ = eligible(cfg)
    leaves = {s["crop_id"]: s["leaves"] for s in _json(common.REPO_ROOT / cfg["plant_mask"]["out_dir"] / "summary.json")["canopies"]}
    return [r for r in rows if leaves.get(r["crop_id"], 0) > 0]


def sample(cfg: dict) -> None:
    rows = with_proposal(cfg)
    chosen = draw_sample(rows, cfg["sample"])
    doc = {"run_id": cfg["run_id"], "rule": {k: v for k, v in cfg["sample"].items() if not k.startswith("_")}, "eligible": len(rows),
           "eligible_by_stratum": {f"{g}|{d}": n for (g, d), n in sorted(Counter((r["group"], r["date"]) for r in rows).items())},
           "chosen_by_stratum": {f"{g}|{d}": n for (g, d), n in sorted(Counter((c["group"], c["date"]) for c in chosen).items())},
           "photos": len({c["photo_id"] for c in chosen}), "canopies": chosen}
    write_new(common.REPO_ROOT / "runs" / cfg["run_id"] / "sample_random.json", doc)
    print(json.dumps({"tool": "plant_mask.sample", "eligible": len(rows), "chosen": len(chosen), "photos": doc["photos"],
                      "by_group": dict(Counter(c["group"] for c in chosen)), "by_date": dict(sorted(Counter(c["date"] for c in chosen).items()))}))


def page(cfg: dict) -> None:
    pc = cfg["page"]
    page_dir = common.REPO_ROOT / pc["dir"]
    page_dir.mkdir(parents=True, exist_ok=False)
    for key in ("mask_human_dir", "state_human_dir"):
        (common.REPO_ROOT / pc[key]).mkdir(parents=True, exist_ok=True)
    chosen = {c["crop_id"] for c in _json(common.REPO_ROOT / "runs" / cfg["run_id"] / "sample_random.json")["canopies"]}
    up = "../" * len(Path(pc["dir"]).parts)
    canopies = _json(common.REPO_ROOT / cfg["sources"]["canopy_boxes_json"])["photos"]
    leaves = {}                           # photo_id -> the photo's leaf masks, for the merge candidates
    to_crop = lambda parts, x0, y0: [{"leaf_id": p["leaf_id"], "polygons": [[[round(x - x0), round(y - y0)] for x, y in poly] for poly in p["polygons"]]}
                                     for p in parts]
    items = []
    for r in sorted(with_proposal(cfg), key=lambda r: r["crop_id"]):
        proposal = _json(common.REPO_ROOT / cfg["plant_mask"]["out_dir"] / f"{r['crop_id']}.json")
        x0, y0 = proposal["crop"][:2]
        fid = r["photo_id"]
        if fid not in leaves:
            leaves[fid] = _json(common.REPO_ROOT / cfg["sources"]["leaf_masks_dir"] / f"{fid}.json")["leaves"]
        items.append({"crop_id": r["crop_id"], "photo_id": r["photo_id"], "canopy_id": r["canopy_id"], "group": r["group"], "random": r["crop_id"] in chosen,
                      "crop": proposal["crop"], "proposal_sha256": proposal["parts_sha256"],
                      "thumb": f"{up}{cfg['sources']['crops_dir']}/review/{r['crop_id']}.jpg", "full": f"{up}{cfg['sources']['crops_dir']}/{r['crop_id']}.png",
                      "parts": to_crop(proposal["parts"], x0, y0),
                      "others": to_crop(other_parts(r["canopy_id"], canopies[fid]["canopies"], leaves[fid], proposal["crop"]), x0, y0)})
    shutil.copyfile(PAGE, page_dir / "index.html")
    data = {"proposal": cfg["plant_mask"]["proposal_name"], "labels_root": "data/labels", "pick_max": cfg["sample"]["owner_pick_max"],
            "states": pc["states"], "items": items}
    write_new(page_dir / "data.js", "window.PLANT_DATA = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", text=True)
    print(json.dumps({"tool": "plant_mask.page", "page": (page_dir / "index.html").as_posix(), "items": len(items), "random": len(chosen)}))


def contract_text(cfg: dict, counts: dict) -> str:
    block = lambda name: json.dumps({k: v for k, v in cfg[name].items() if not k.startswith("_")}, ensure_ascii=False, indent=1)
    return f"""# CONTRACT — {cfg['run_id']} (phase S1: plant-mask proposals, sample, owner page)

Written before any proposal was computed. Prompt: CLI_PROMPT_HOMEFARM_C_PLANT_MASK_RELATIVE_COLOUR_STATE_2026-11-26; decision C37.
The S2 feature parameters (bins, k list, band width, direction rules) are NOT declared yet: they are added to
config/plant_state.json and to this run folder (CONTRACT_S2.md) before S2 computes anything.

## Mask source
{block('plant_mask')}

- Proposal, not truth. Leaf masks: public untuned SAM 2.1 base+ prompted with leaf_box_detector_v14 v1 boxes (status cv_only).
- Clean-up: each leaf mask was cleaned on its own when it was made (config.json thresholds.leaf_colour.mask:
  proportional, open_share 0.02, close_share 0.04, holes filled; the px used are in each leaf's open_px / close_px).
  Nothing is applied to the union.
- Neighbouring plants: a leaf belongs to one canopy only (ownership rule above), so a neighbour's leaf is not in the union.
- No colour rule makes or trims the mask. features.baseline_area (ExG + Otsu) is not used.
- Known limits: petioles excluded; leaves the leaf detector missed are missing; a leaf whose box centre falls in the
  neighbour's canopy box goes to the neighbour.

## Inputs (read-only)
{block('sources')}

Counts at the start: {json.dumps(counts)}

## Sample
{block('sample')}

## Owner page
{block('page')}

- Mask answer: ok / edited / rejected. `edited` only when a whole leaf is missing or pot, soil or a neighbour is inside.
- State answer: ticked before any feature exists. No threshold is declared in this phase; none is needed.
"""


if __name__ == "__main__":
    {"propose": propose, "sample": sample, "page": page}[sys.argv[1]](load())
