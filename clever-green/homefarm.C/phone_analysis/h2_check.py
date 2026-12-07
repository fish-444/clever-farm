"""H2 check on phone photos (tomato): the owner's answers from the `tomato_leaf_check` page, as shares.

Reads every finished answer of `tomato_leaf_check` and reports the shares of whole leaflet / merged /
fragment / not a leaf, before and after the Step 3 clean-up (opening, closing, fill, minimum area, then
elongation, image border and low score), each with a Wilson 95 % interval, and how many masks each
step removed per answer. Tray photos are also reported per tray; trays whose photos the M1 model
inside H2 was trained on carry the flag `m1_trained_on_this_tray` (their shares may look better than
they would on plants M1 has not seen).

Gate: `thresholds.tomato_leaf_check.max_not_a_leaf_share`. While it is null (not confirmed by the
owner) the shares are reported with no verdict. When set: `pass` if the "not a leaf" share after the
filters is at or below it, else `fail` = "fine-tune needed"; `features` then writes H2 rows with
`model_status = below_gate`.
The intervals assume independent masks; masks of one plant are not independent, so the real
uncertainty is wider. Nothing here is "validated": it is what was measured on these photos.

Output: `<features folder>/h2_check.json` and one JSON line.
Use: python -m phone_analysis.h2_check --config config/config.json
"""

import argparse
import json
import math
from collections import Counter

from phone_analysis import common, features, labels
from phone_analysis.common import EXIT_OK

TOOL = "h2_check"
VERDICTS = ("whole_leaflet", "merged", "fragment", "not_a_leaf")


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    """Wilson score interval of a share k / n (95 % for z = 1.96)."""
    if n == 0:
        return None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def shares(counts: Counter) -> dict:
    n = sum(counts[v] for v in VERDICTS)
    return {"masks": n, **{v: {"n": counts[v], "share": round(counts[v] / n, 4) if n else None, "wilson95": wilson(counts[v], n)}
                           for v in VERDICTS}}


def check(config: dict) -> dict:
    cfg = features.parameters(config)
    before, after, removed = Counter(), Counter(), {}
    photos, plants = 0, set()
    tray_cfg = config["thresholds"]["split"].get("tray_pos") or {}
    tray_of = {pos: k for k, group in enumerate(tray_cfg.get("groups") or [], start=1) for pos in group}
    m1_trays = {k for k, group in enumerate(tray_cfg.get("groups") or [], start=1)
                if sorted(group) in [sorted(g) for g in tray_cfg.get("m1_trained_groups") or []]}
    per_tray: dict = {}
    for answer in labels.load(config, "tomato_leaf_check"):
        if not answer.get("done"):
            continue
        root = config["paths"]["phone_root" if answer["source"]["kind"] == "phone" else "roboflow_root"]
        stem = answer["key"].split("__", 1)[1]
        proposal_path = common.repo_path(root) / answer["source"]["id"] / "proposals" / "tomato_leaf_check" / f"{stem}.json"
        scores = {}
        if proposal_path.is_file():
            scores = {o["id"]: o.get("score") for o in json.loads(proposal_path.read_text(encoding="utf-8"))["objects"]}
        judged = [o for o in answer["objects"] if o.get("verdict") in VERDICTS and o.get("polygons")]
        if not judged:
            continue
        photos += 1
        plants.add(answer["photo"].get("plant_id"))
        tray = tray_of.get(answer["photo"].get("tray_pos"))
        if tray is not None:
            per_tray.setdefault(tray, {"photos": 0, "before": Counter(), "after": Counter()})["photos"] += 1
        for obj in judged:
            before[obj["verdict"]] += 1
            if tray is not None:
                per_tray[tray]["before"][obj["verdict"]] += 1
            prepared = features.prepare_mask(obj["polygons"], tuple(answer["img_size"]), cfg, tomato_filters=True,
                                             score=scores.get(obj.get("from_proposal")))
            if prepared["removed"]:
                removed.setdefault(prepared["removed"], Counter())[obj["verdict"]] += 1
            else:
                after[obj["verdict"]] += 1
                if tray is not None:
                    per_tray[tray]["after"][obj["verdict"]] += 1
    gate = config["thresholds"]["tomato_leaf_check"]["max_not_a_leaf_share"]
    result = {"photos": photos, "plants": sorted(p for p in plants if p), "before_filters": shares(before), "after_filters": shares(after),
              "removed_by_filter": {name: dict(counts) for name, counts in removed.items()},
              "per_tray": {f"tray_{k}": {"photos": v["photos"], "flags": ["m1_trained_on_this_tray"] if k in m1_trays else [],
                                         "before_filters": shares(v["before"]), "after_filters": shares(v["after"])}
                           for k, v in sorted(per_tray.items())},
              "filters": {**cfg["mask"], **cfg["tomato_filters"]},
              "note": "H2 here is the reduced H2 (docs/decisions.md); intervals assume independent masks; not a validation"}
    share = result["after_filters"]["not_a_leaf"]["share"]
    if gate is None:
        result["gate"] = {"max_not_a_leaf_share": None, "verdict": None, "reason": "gate not confirmed by the owner: shares only"}
    elif share is None:
        result["gate"] = {"max_not_a_leaf_share": gate, "verdict": None, "reason": "no judged masks"}
    else:
        passed = share <= gate
        interval = result["after_filters"]["not_a_leaf"]["wilson95"]
        result["gate"] = {"max_not_a_leaf_share": gate, "verdict": "pass" if passed else "fail",
                          "message": None if passed else "fine-tune needed",
                          "weak": bool(interval[0] <= gate <= interval[1]),
                          "reason": "the 95 % interval contains the gate value" if interval[0] <= gate <= interval[1] else None}
    return result


def run(args: argparse.Namespace) -> tuple[int, dict]:
    config = common.load(args.config)
    result = check(config)
    path = common.repo_path(config["paths"]["leaf_features_csv"]).parent / "h2_check.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    common.write_json(path, result)
    return EXIT_OK, {**result, "h2_check": path.as_posix()}


def main(argv: list[str] | None = None) -> int:
    return common.run_cli(TOOL, common.make_parser(TOOL, "Shares of the tomato leaf-check answers, before and after the filters."), run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
