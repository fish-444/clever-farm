"""Final manifest: one row per main file -> data/sorted/manifest.csv.

class = the owner's answer (human/labels.json) if there is one, else the rule label, else
'unlabelled'. A proposal is never used as the class; it is only compared (proposal_agrees).
Exit 1 (gate) when a main file is still 'unlabelled' or unreadable; 'unsure' saved by the owner
is kept as 'unsure' and only counted.
Usage: python -m phone_analysis.sort.manifest --config config/config.json
"""

from pathlib import Path

from phone_analysis.common import EXIT_GATE_FAILED, EXIT_OK, load, make_parser, run_cli
from phone_analysis.sort.common import (CLASSES, SOURCES_PATH, inventory_path, load_sources,
                                        manifest_path, proposals_path, read_csv,
                                        read_human_labels, read_human_views, write_csv)
from phone_analysis.sort.rules import rule_label, rule_proposal

COLUMNS = ["file_id", "path", "source", "class", "label_source", "proposal_class",
           "proposal_agrees", "rule_proposal", "view", "exif_datetime", "width", "height", "notes"]


def build_rows(cfg: dict, inventory: list[dict], proposals: dict[str, dict],
               human: dict[str, str], views: dict[str, str] | None = None) -> list[dict]:
    """`rule_proposal` (source hint) is shown but never the class; `view` (top/side) is the
    owner's mark and is kept only for tomato_individual rows."""
    views = views or {}
    sources = {s["name"]: s for s in cfg["sources"]}
    dup_counts: dict[str, int] = {}
    for row in inventory:
        if row["dup_of"]:
            dup_counts[row["dup_of"]] = dup_counts.get(row["dup_of"], 0) + 1
    rows = []
    for row in inventory:
        if row["dup_of"] or row["kind"] == "other":
            continue  # duplicates point to their main row; non-image files are only listed
        rule = rule_label(row, sources[row["source"]], cfg)
        notes = [row["flags"]] if row["flags"] else []
        if row["error"]:
            klass, how = "unreadable", "none"
            notes.append(row["error"])
        elif row["file_id"] in human:
            klass, how = human[row["file_id"]], "human"
            if rule and rule[0] != klass:
                notes.append(f"rule_overridden:{rule[0]}")
        elif rule:
            klass, how = rule
        else:
            klass, how = "unlabelled", "none"
        if dup_counts.get(row["file_id"]):
            notes.append(f"duplicates:{dup_counts[row['file_id']]}")
        proposal = proposals.get(row["file_id"], {}).get("top_class", "")
        agrees = ""
        if proposal and klass in CLASSES:
            agrees = "true" if proposal == klass else "false"
        rows.append({"file_id": row["file_id"], "path": row["path"], "source": row["source"],
                     "class": klass, "label_source": how, "proposal_class": proposal,
                     "proposal_agrees": agrees,
                     "rule_proposal": rule_proposal(row, sources[row["source"]], cfg) or "",
                     "view": views.get(row["file_id"], "") if klass == "tomato_individual" else "",
                     "exif_datetime": row["exif_datetime"],
                     "width": row["width"], "height": row["height"], "notes": ";".join(notes)})
    return rows


def agreement(rows: list[dict]) -> dict:
    """How often the proposal matched the owner's answer (human-labelled photos only)."""
    def share(subset: list[dict]) -> dict:
        n = len(subset)
        hits = sum(r["proposal_agrees"] == "true" for r in subset)
        return {"n": n, "agree": hits, "share": round(hits / n, 3) if n else None}
    judged = [r for r in rows if r["label_source"] == "human" and r["proposal_agrees"]]
    return {"overall": share(judged),
            "per_class": {c: share([r for r in judged if r["class"] == c]) for c in CLASSES}}


def run(args) -> tuple[int, dict]:
    load(args.config)
    cfg = load_sources(args.sources)
    inventory = read_csv(inventory_path(cfg))
    proposals = {r["file_id"]: r for r in read_csv(proposals_path(cfg))} \
        if proposals_path(cfg).exists() else {}
    rows = build_rows(cfg, inventory, proposals, read_human_labels(cfg), read_human_views(cfg))
    write_csv(manifest_path(cfg), COLUMNS, rows)
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["class"]] = counts.get(r["class"], 0) + 1
    open_items = counts.get("unlabelled", 0) + counts.get("unreadable", 0)
    code = EXIT_GATE_FAILED if open_items else EXIT_OK
    return code, {"manifest": str(manifest_path(cfg)), "main_files": len(rows), "counts": counts,
                  "unsure": counts.get("unsure", 0), "open_items": open_items,
                  "agreement": agreement(rows)}


def main(argv: list[str] | None = None) -> int:
    parser = make_parser("sort.manifest", "Build the final manifest (class per main file).")
    parser.add_argument("--sources", type=Path, default=SOURCES_PATH)
    return run_cli("sort.manifest", parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
