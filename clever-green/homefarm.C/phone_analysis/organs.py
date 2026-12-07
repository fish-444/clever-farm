"""Alocasia organs, phase G1 (decision C39): the labelling sample, the owner's page, SAM line proposals, skeleton graphs.

  python -m phone_analysis.organs sample   # CONTRACT.md + runs/<run_id>/sample_g1.json (the items the page shows)
  python -m phone_analysis.organs page     # the page, rebuilt outside OneDrive (config/organs.json page.dir)
  python -m phone_analysis.organs sam      # SAM 2.1 proposals along the owner's petiole lines (new files only), then the page index
  python -m phone_analysis.organs graph    # skeletons and graphs of the owner's answers -> runs/<run_id>/graphs/

This is ANNOTATION-ASSISTED, not automatic: no trained axial-organ model exists (G4). Axial masks come from the owner's
drawn lines or from SAM proposals the owner accepted. Answers are written only by the page (data/labels/alocasia_organs/
human/); proposals go to data/proposals/alocasia_organs_sam_v1/; nothing existing is overwritten.
Coordinates in every output: x, y pixels of the orientation-applied original photo; item pixels = crop pixels at scale 1.
"""

import csv
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from phone_analysis import common, organ_graph, preprocess
from phone_analysis.foliage_draft import leaf_instances

CONFIG = common.REPO_ROOT / "config" / "organs.json"
PAGE = common.REPO_ROOT / "phone_analysis" / "organ_page.html"
TASK = "alocasia_organs"
TOOL_VERSION = "phone_analysis.organs 1.0"


def load(path: Path = CONFIG) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _clean(d: dict) -> dict:
    return {k: (_clean(v) if isinstance(v, dict) else v) for k, v in d.items() if not k.startswith("_")}


def params_sha256(cfg: dict) -> str:
    keep = {k: cfg[k] for k in ("image_source", "sources", "schema", "sample", "sam", "skeleton", "blade")}
    return hashlib.sha256(json.dumps([TOOL_VERSION, _clean(keep)], sort_keys=True).encode()).hexdigest()


def run_dir(cfg: dict) -> Path:
    return common.REPO_ROOT / "runs" / cfg["run_id"]


def write_new(path: Path, data, text: bool = False) -> None:
    path = Path(path)
    if path.exists():
        raise SystemExit(f"would overwrite {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if text else json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")


def declare(cfg: dict) -> Path:
    """CONTRACT.md before anything is computed; later runs must declare the same parameters."""
    contract = run_dir(cfg) / "CONTRACT.md"
    sha = params_sha256(cfg)
    if not contract.exists():
        show = lambda k: json.dumps(_clean(cfg[k]), ensure_ascii=False, indent=1)
        write_new(contract, f"""# CONTRACT — {cfg['run_id']} (organs G1: sample, owner page, SAM line proposals, skeleton graphs)

Written before any item, proposal or graph was made. Prompt: CLI_PROMPT_HOMEFARM_C_SINGLE_IMAGE_ORGAN_SKELETON_ATTACHMENT_DEPTH_ALOCASIA_2026-11-29;
decision C39 (docs/decisions.md). params_sha256: {sha}. Tool: {TOOL_VERSION}.
Annotation-assisted: no trained axial model exists. SAM outputs are proposals; graphs of owner lines are geometry of
human marks. Every value is image-plane, single view, in pixels; no metric unit, no verdict.

## Image source
{cfg['image_source']} (C38 K1 answer 3, C39): canopy crop PNGs, or the whole photo via preprocess.to_srgb.

## Sources (read-only)
{show('sources')}

## Schema
{show('schema')}

## Sample
{show('sample')}

## SAM line proposals
{show('sam')}

## Skeleton, graph, pruning
{show('skeleton')}

## Blade base / tip candidates
{show('blade')}

Nothing here is tuned on a score. A change of any value above is a new run_id.
""", text=True)
    elif f"params_sha256: {sha}" not in contract.read_text(encoding="utf-8"):
        raise SystemExit(f"{contract} declares other parameters; a change is a new run_id")
    return contract


# ---------------------------------------------------------------- sample and items
def _manifest(cfg: dict) -> dict:
    with open(common.REPO_ROOT / cfg["sources"]["manifest_csv"], encoding="utf-8-sig", newline="") as handle:
        return {r["file_id"]: r for r in csv.DictReader(handle)}


def items(cfg: dict) -> list[dict]:
    """The G1 items: every canopy of each scene group's first photo; a photo without canopy boxes is one whole item."""
    boxes = _json(common.REPO_ROOT / cfg["sources"]["canopy_boxes_json"])["photos"]
    with open(common.REPO_ROOT / cfg["sources"]["crops_dir"] / "crops.csv", encoding="utf-8", newline="") as handle:
        crops = {r["crop_id"]: r for r in csv.DictReader(handle)}
    manifest = _manifest(cfg)
    out = []
    for group_no, group in enumerate(cfg["sample"]["scene_groups"], start=1):
        photo = group[0]
        canopies = boxes.get(photo, {}).get("canopies", [])
        for canopy in canopies:
            row = crops[canopy["canopy_id"]]
            out.append({"item_id": canopy["canopy_id"], "photo_id": photo, "canopy_id": canopy["canopy_id"], "kind": "canopy", "scene_group": group_no,
                        "scene_photos": group, "crop": [int(row[k]) for k in ("crop_x1", "crop_y1", "crop_x2", "crop_y2")]})
        if not canopies:
            width, height = (int(manifest[photo]["width"]), int(manifest[photo]["height"])) if manifest[photo]["width"] else (None, None)
            out.append({"item_id": f"{photo}_whole", "photo_id": photo, "canopy_id": None, "kind": "whole_photo", "scene_group": group_no,
                        "scene_photos": group, "crop": [0, 0, width, height]})
    return out


def sample(cfg: dict) -> dict:
    declare(cfg)
    found = items(cfg)
    write_new(run_dir(cfg) / "sample_g1.json", {"run_id": cfg["run_id"], "rule": cfg["sample"]["rule"], "scene_groups": len(cfg["sample"]["scene_groups"]),
                                                 "items": found})
    return {"scene_groups": len(cfg["sample"]["scene_groups"]), "items": len(found), "canopy_items": sum(i["kind"] == "canopy" for i in found),
            "whole_photo_items": sum(i["kind"] == "whole_photo" for i in found)}


def _sample_items(cfg: dict) -> list[dict]:
    path = run_dir(cfg) / "sample_g1.json"
    if not path.exists():
        raise SystemExit("run `python -m phone_analysis.organs sample` first")
    return _json(path)["items"]


def item_image(cfg: dict, item: dict) -> Path:
    """The full-resolution image of an item: the canopy crop PNG, or the whole photo as a JPEG in the page folder."""
    if item["kind"] == "canopy":
        return common.REPO_ROOT / cfg["sources"]["crops_dir"] / f"{item['item_id']}.png"
    return Path(cfg["page"]["dir"]) / "images" / f"{item['photo_id']}.jpg"


def leaf_parts(cfg: dict, item: dict, cache: dict) -> list[dict]:
    """Leaf-mask proposals owned by the item's canopy, in crop pixels (none for whole-photo items)."""
    if item["kind"] != "canopy":
        return []
    photo = item["photo_id"]
    if photo not in cache:
        path = common.REPO_ROOT / cfg["sources"]["leaf_masks_dir"] / f"{photo}.json"
        canopies = _json(common.REPO_ROOT / cfg["sources"]["canopy_boxes_json"])["photos"][photo]["canopies"]
        leaves = _json(path)["leaves"] if path.exists() else []
        cache[photo] = (canopies, leaves)
    canopies, leaves = cache[photo]
    x0, y0 = item["crop"][:2]
    return [{"leaf_id": leaf["leaf_id"], "polygons": [[[round(x - x0), round(y - y0)] for x, y in poly] for poly in leaf["polygons"]]}
            for leaf in leaves if leaf.get("polygons") and leaf_instances.owner_canopy(leaf["box"], canopies) == item["canopy_id"]]


# ---------------------------------------------------------------- the page (rebuildable, outside OneDrive)
def page(cfg: dict) -> dict:
    declare(cfg)
    page_dir = build_page(cfg, _sample_items(cfg), Path(cfg["page"]["dir"]))
    index = write_proposal_index(cfg)
    return {"page": (page_dir / "index.html").as_posix(), "items": len(_sample_items(cfg)), "proposals_indexed": index}


def build_page(cfg: dict, page_items: list[dict], page_dir: Path, model_lines: dict | None = None) -> Path:
    """index.html + data.js (+ model.js: model line proposals per item, empty for the G1 page) in page_dir.
    Whole-photo item images are written into cfg["page"]["dir"]/images (pass a cfg whose page.dir is page_dir)."""
    pc = cfg["page"]
    (page_dir / "images").mkdir(parents=True, exist_ok=True)
    (common.REPO_ROOT / pc["human_dir"]).mkdir(parents=True, exist_ok=True)
    manifest, cache, data_items = _manifest(cfg), {}, []
    for item in page_items:
        image = item_image(cfg, item)
        if item["kind"] == "whole_photo" and not image.exists():
            with Image.open(manifest[item["photo_id"]]["path"]) as raw:
                raw.load()
                srgb, _ = preprocess.to_srgb(raw)
            srgb.save(image, quality=int(pc["whole_photo_jpeg_quality"]))
        thumb = page_dir / "images" / f"{item['item_id']}_thumb.jpg"
        with Image.open(image) as im:
            size = im.size
            if not thumb.exists():
                small = im.convert("RGB")
                small.thumbnail((pc["thumb_long_side_px"],) * 2)
                small.save(thumb, quality=85)
        crop = item["crop"] if item["kind"] == "canopy" else [0, 0, size[0], size[1]]
        if [crop[2] - crop[0], crop[3] - crop[1]] != list(size):
            raise SystemExit(f"{item['item_id']}: image size {size} differs from the crop {crop}")
        data_items.append({**item, "crop": crop, "image": image.resolve().as_uri(), "thumb": thumb.resolve().as_uri(),
                           "parts": leaf_parts(cfg, item, cache), "default_width": max(2, round(pc["default_width_share"] * max(size)))})
    shutil.copyfile(PAGE, page_dir / "index.html")
    data = {"task": TASK, "labels_root": pc["labels_root"], "human_dir": pc["human_dir"], "width_step": pc["width_step_px"],
            "plant_base_visibility": cfg["schema"]["plant_base_visibility"], "items": data_items}
    (page_dir / "data.js").write_text("window.ORGAN_DATA = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    (page_dir / "model.js").write_text("window.ORGAN_MODEL = " + json.dumps(model_lines or {}, separators=(",", ":")) + ";\n", encoding="utf-8")
    return page_dir


# ---------------------------------------------------------------- answers
def read_answers(cfg: dict) -> dict:
    """{item_id: answer}; for the same item the later saved_at wins; a `cleared` answer removes the item."""
    best = {}
    for path in sorted((common.REPO_ROOT / cfg["page"]["human_dir"]).glob("*.json")):
        doc = _json(path)
        for a in doc if isinstance(doc, list) else [doc]:
            if a.get("task") == TASK and a.get("item_id") and str(a.get("saved_at") or "") >= str(best.get(a["item_id"], {}).get("saved_at") or ""):
                best[a["item_id"]] = a
    return {k: a for k, a in best.items() if not a.get("cleared")}


def line_key(points, width_px) -> str:
    """The same string the page builds with JSON.stringify([points, width]) (integers only)."""
    return json.dumps([[[int(x), int(y)] for x, y in points], int(width_px)], separators=(",", ":"))


def _key8(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:8]


# ---------------------------------------------------------------- SAM line proposals
def proposal_path(cfg: dict, item_id: str, axial_id: str, key: str) -> Path:
    return common.REPO_ROOT / cfg["sam"]["out_dir"] / item_id / f"{axial_id}_{_key8(key)}.json"


def write_proposal_index(cfg: dict) -> int:
    """proposals.js in the page folder: {item_id: {axial_id: proposal}} of the newest proposal per line version."""
    root = common.REPO_ROOT / cfg["sam"]["out_dir"]
    index = {}
    for path in sorted(root.glob("*/*.json")) if root.exists() else []:
        doc = _json(path)
        index.setdefault(doc["item_id"], {})[f"{doc['axial_id']}|{doc['line_key']}"] = {k: doc[k] for k in ("axial_id", "line_key", "polygons", "sam_score", "sha256")} | {"file": path.relative_to(common.REPO_ROOT).as_posix()}
    page_dir = Path(cfg["page"]["dir"])
    page_dir.mkdir(parents=True, exist_ok=True)
    (page_dir / "proposals.js").write_text("window.ORGAN_PROPOSALS = " + json.dumps(index, separators=(",", ":")) + ";\n", encoding="utf-8")
    return sum(len(v) for v in index.values())


def sam(cfg: dict, max_items: int | None = None) -> dict:
    declare(cfg)
    from phone_analysis.providers.sam_points import SamLinePrompt

    config = common.load(common.REPO_ROOT / "config" / "config.json")
    by_item = {i["item_id"]: i for i in _sample_items(cfg)}
    todo = {}
    for item_id, answer in read_answers(cfg).items():
        lines = [{"axial_id": a["axial_id"], "points": a["points"], "width_px": a["width_px"], "key": line_key(a["points"], a["width_px"])}
                 for a in answer.get("axial", []) if len(a["points"]) >= 2]
        lines = [l for l in lines if not proposal_path(cfg, item_id, l["axial_id"], l["key"]).exists()]
        if lines and item_id in by_item:
            todo[item_id] = lines
    made, waiting = 0, 0
    if max_items is not None and len(todo) > max_items:   # one batch per call keeps a PC run short (C38 rule 5)
        waiting = len(todo) - max_items
        todo = dict(list(todo.items())[:max_items])
    if todo:
        provider = SamLinePrompt(config, cfg["sam"])
        for item_id, lines in todo.items():
            with Image.open(item_image(cfg, by_item[item_id])) as image:
                image.load()
                found = provider.detect_lines(image.convert("RGB"), lines)
            for line, prop in zip(lines, found):
                doc = {"schema": "organ-sam-proposal-1", "label_source": "auto_proposal", "proposal": cfg["sam"]["proposal_name"], "item_id": item_id,
                       "axial_id": line["axial_id"], "line_key": line["key"], "model": provider.info, "prompt": prop["prompt"], "sam_score": prop["sam_score"],
                       "polygons": prop["polygons"], "coordinates": "item (crop) pixels; photo = crop origin + item pixels", "crop": by_item[item_id]["crop"]}
                doc["sha256"] = hashlib.sha256(json.dumps(doc["polygons"], sort_keys=True).encode()).hexdigest()
                write_new(proposal_path(cfg, item_id, line["axial_id"], line["key"]), doc)
                made += 1
    return {"items_done_now": len(todo), "items_waiting": waiting, "proposals_made": made, "proposals_indexed": write_proposal_index(cfg)}


# ---------------------------------------------------------------- graphs
def item_graph(cfg: dict, item: dict, answer: dict, parts: list[dict]) -> dict:
    """Skeleton graphs and blade candidates of one answered item; every point in photo pixels."""
    x0, y0, x1, y1 = item["crop"]
    shape = (y1 - y0, x1 - x0)
    frame = organ_graph.Frame(x0=x0, y0=y0)
    exclusion = organ_graph.polygon_mask(shape, answer.get("exclude", [])) if answer.get("exclude") else None
    to_photo = lambda pts: frame.to_photo(pts).tolist()
    owner_points = [p["xy"] for p in answer.get("blade_points", [])] + ([answer["plant_base"]["xy"]] if answer.get("plant_base") else [])
    axial_out, ends = [], []
    for a in answer.get("axial", []):
        prop = a.get("proposal") or {}
        drawn = [a["points"][0], a["points"][-1]]
        if prop.get("verdict") == "accepted":
            doc = _json(common.REPO_ROOT / prop["file"])
            if doc["sha256"] != prop["sha256"]:
                raise SystemExit(f"{item['item_id']} {a['axial_id']}: the accepted proposal changed")
            mask, provenance = organ_graph.polygon_mask(shape, doc["polygons"]), f"proposal:{cfg['sam']['proposal_name']} (owner accepted)"
        else:
            mask, provenance = organ_graph.line_mask(shape, a["points"], a["width_px"]), "human_line"
        record = organ_graph.axial_record(mask, frame, to_photo(owner_points + drawn), exclusion, cfg["skeleton"])
        if record["excluded_skeleton_px"] and provenance == "human_line":
            record["flags"] = ["human_line_in_exclude_region"]
        if record["skeleton_pruned"]:
            ends += [e["xy"] for e in record["skeleton_pruned"]["endpoints"]]
        axial_out.append({"axial_id": a["axial_id"], "organ": a["organ"], "provenance": provenance, "drawn_line_photo": to_photo(a["points"]),
                          "drawn_width_px": a["width_px"], "drawn_order": "first point = plant-base end (page instruction)",
                          "owner_blade_link": a.get("blade_leaf_id"), "owner_group": a.get("group_id"), "owner_group_order": a.get("group_order"),
                          "owner_whole_visible": a.get("whole_visible"), **record})
    blades = []
    human_points = {}
    for p in answer.get("blade_points", []):
        if p.get("leaf_id"):
            human_points.setdefault(p["leaf_id"], {})["base" if p["kind"] == "blade_base" else "tip"] = to_photo([p["xy"]])[0]
    for part in parts:
        mask = organ_graph.polygon_mask(shape, part["polygons"])
        blades.append({"leaf_id": part["leaf_id"], "provenance": "proposal:leaf_instances_v2 (SAM 2.1 base+, untuned)",
                       **organ_graph.blade_candidates(mask, frame, ends, human_points.get(part["leaf_id"], {}), cfg["blade"])})
    return {"axial": axial_out, "blades": blades, "unlinked_blade_points": [p for p in answer.get("blade_points", []) if not p.get("leaf_id")]}


def graph(cfg: dict) -> dict:
    declare(cfg)
    by_item = {i["item_id"]: i for i in _sample_items(cfg)}
    cache, made, reused, skipped = {}, 0, 0, []
    for item_id, answer in sorted(read_answers(cfg).items()):
        item = by_item.get(item_id)
        if item is None:
            skipped.append({"item_id": item_id, "reason": "not in sample_g1.json"})
            continue
        if answer.get("status") != "labelled":
            skipped.append({"item_id": item_id, "reason": answer.get("status")})
            continue
        answer_sha = hashlib.sha256(json.dumps(answer, sort_keys=True).encode()).hexdigest()
        target = run_dir(cfg) / "graphs" / item_id / f"{answer_sha[:12]}.json"   # cache by input hash
        if target.exists():
            reused += 1
            continue
        if item["kind"] == "whole_photo":
            with Image.open(item_image(cfg, item)) as im:
                item = {**item, "crop": [0, 0, im.width, im.height]}
        result = item_graph(cfg, item, answer, leaf_parts(cfg, item, cache))
        write_new(target, {"schema": "organ-graph-1", "run_id": cfg["run_id"], "params_sha256": params_sha256(cfg), "tool_version": TOOL_VERSION,
                           "item_id": item_id, "photo_id": item["photo_id"], "canopy_id": item["canopy_id"], "answer_saved_at": answer["saved_at"],
                           "answer_sha256": answer_sha, "image_source": cfg["image_source"],
                           "coordinates": "x, y pixels of the orientation-applied original photo (x right, y down)",
                           "transform": organ_graph.Frame(x0=item["crop"][0], y0=item["crop"][1]).describe(),
                           "status_note": "geometry of the owner's marks and of accepted proposals; image-plane, single view, pixels; no trained model",
                           "plant_base": None if not answer.get("plant_base") else {**answer["plant_base"], "xy": organ_graph.Frame(x0=item["crop"][0], y0=item["crop"][1]).to_photo([answer["plant_base"]["xy"]]).tolist()[0], "provenance": "human"},
                           **result})
        made += 1
    return {"answers": len(read_answers(cfg)), "graphs_made": made, "graphs_reused": reused, "skipped": skipped}


STEPS = {"sample": sample, "page": page, "sam": sam, "graph": graph}


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser("organs", "Alocasia organs G1: sample, page, SAM line proposals, skeleton graphs.")
    parser.add_argument("step", choices=sorted(STEPS))
    parser.add_argument("--organs-config", type=Path, default=CONFIG)
    parser.add_argument("--max-items", type=int, default=None, help="sam: at most this many items per call")
    run = lambda args: STEPS[args.step](load(args.organs_config), args.max_items) if args.step == "sam" else STEPS[args.step](load(args.organs_config))
    return common.run_cli("organs", parser, lambda args: (common.EXIT_OK, {"step": args.step, **run(args)}), argv)


if __name__ == "__main__":
    raise SystemExit(main())
