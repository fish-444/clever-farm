"""Zero-shot class proposals with a public image-text model -> data/sorted/proposals.csv.

A proposal is never the final label (COMMON rule 2). Every main image gets one, including the
rule-labelled ones, so the review page can show where a rule looks wrong.
Usage: python -m phone_analysis.sort.proposals --config config/config.json [--limit N]
"""

import hashlib
import time
from pathlib import Path

from phone_analysis.common import EXIT_OK, load, make_parser, run_cli
from phone_analysis.sort.common import (CLASSES, PROMPTS_PATH, SOURCES_PATH, inventory_path,
                                        load_json, load_sources, previews_dir, proposals_path,
                                        read_csv, write_csv)
from phone_analysis.common import repo_path

COLUMNS = ["file_id", "top_class", "top_score", "second_class", "second_score", "margin",
           "model", "seconds"]


def rank_classes(similarities: dict[str, float], scale: float) -> list[tuple[str, float]]:
    """Class score = softmax over (scale x best prompt similarity of the class)."""
    import math
    logits = {c: scale * s for c, s in similarities.items()}
    top = max(logits.values())
    exps = {c: math.exp(v - top) for c, v in logits.items()}
    total = sum(exps.values())
    return sorted(((c, e / total) for c, e in exps.items()), key=lambda kv: -kv[1])


def _load_model(spec: dict, prompts: dict):
    import open_clip
    import torch
    model, _, preprocess = open_clip.create_model_and_transforms(
        spec["name"], pretrained=spec["pretrained"])
    model.eval()
    tokenizer = open_clip.get_tokenizer(spec["name"])
    flat = [(c, p) for c in CLASSES for p in prompts[c]]
    with torch.no_grad():
        text = model.encode_text(tokenizer([p for _, p in flat]))
        text = text / text.norm(dim=-1, keepdim=True)
    return model, preprocess, flat, text, float(model.logit_scale.detach().exp())


def run(args) -> tuple[int, dict]:
    import torch
    from PIL import Image
    load(args.config)
    cfg = load_sources(args.sources)
    spec_file = load_json(repo_path(args.prompts))
    model_spec, prompts = spec_file["model"], spec_file["prompts"]
    started = time.perf_counter()
    model, preprocess, flat, text, scale = _load_model(model_spec, prompts)
    load_seconds = time.perf_counter() - started
    version = f"open_clip {__import__('open_clip').__version__} {model_spec['name']}/{model_spec['pretrained']}"
    prompts_sha = hashlib.sha256(repo_path(args.prompts).read_bytes()).hexdigest()[:12]

    rows = [r for r in read_csv(inventory_path(cfg)) if r["kind"] == "image" and not r["dup_of"]
            and not r["error"]]
    if args.limit:
        rows = rows[:args.limit]
    out = []
    for row in rows:
        started = time.perf_counter()
        with Image.open(previews_dir(cfg) / f"{row['file_id']}.jpg") as image:
            tensor = preprocess(image.convert("RGB")).unsqueeze(0)
        with torch.no_grad():
            feat = model.encode_image(tensor)
            feat = feat / feat.norm(dim=-1, keepdim=True)
            sims = (feat @ text.T).squeeze(0).tolist()
        best: dict[str, float] = {}
        for (cls, _), sim in zip(flat, sims):
            best[cls] = max(best.get(cls, -1.0), sim)
        (c1, s1), (c2, s2) = rank_classes(best, scale)[:2]
        out.append({"file_id": row["file_id"], "top_class": c1, "top_score": f"{s1:.4f}",
                    "second_class": c2, "second_score": f"{s2:.4f}", "margin": f"{s1 - s2:.4f}",
                    "model": version, "seconds": f"{time.perf_counter() - started:.3f}"})
    write_csv(proposals_path(cfg), COLUMNS, out)
    per_class = {c: sum(o["top_class"] == c for o in out) for c in CLASSES}
    mean_s = sum(float(o["seconds"]) for o in out) / max(len(out), 1)
    return EXIT_OK, {"proposals": str(proposals_path(cfg)), "photos": len(out), "model": version,
                     "prompts_sha256_12": prompts_sha, "model_load_seconds": round(load_seconds, 1),
                     "mean_seconds_per_photo": round(mean_s, 3), "proposed_counts": per_class}


def main(argv: list[str] | None = None) -> int:
    parser = make_parser("sort.proposals", "Zero-shot class proposals (never final labels).")
    parser.add_argument("--sources", type=Path, default=SOURCES_PATH)
    parser.add_argument("--prompts", type=Path, default=PROMPTS_PATH)
    parser.add_argument("--limit", type=int, default=0, help="only the first N photos (a trial)")
    return run_cli("sort.proposals", parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
