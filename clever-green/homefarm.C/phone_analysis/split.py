"""Propose the cross-validation folds of each model from the human answers that exist now.

Rule (COMMON rule 4, rev 6, with the addendum of 2026-11-23 for foliage): grouped cross-validation;
there is no separate held-out set. Photos of the same plant always fall in the same fold.
- Tomato tray photos (a `tray_pos`, no plant identity): **3 folds by tray group**. The positions of
  one tray are overlapping windows on the same plants, so a tray group
  (`thresholds.split.tray_pos.groups`) is never split, and every capture round of a position is in
  the same fold. A group in `thresholds.split.tray_pos.m1_trained_groups` carries the flag
  `m1_trained_on_this_tray`: the M1 model inside H2 was trained on photos of that tray.
- Tomato board photos (identified plants): **folds by plant** (one fold per plant). A single plant
  cannot be split: no folds, no score.
- A tomato photo with no plant identity and no tray position is training data in every fold and is
  never validated on.
- **Foliage models** (addendum decision A6): a pure **random k-fold by photo**
  (`thresholds.split.foliage_random`: k and the seed). No plant or date groups: foliage whole photos
  are snapshots without plant identity. Every such score is labelled `random_photo_split`, with the
  caveat that near-duplicate shots of the same plant may sit on both sides, so scores may be optimistic.

A fold is `{"fold", "kind", "val": [keys], "train": [keys], "val_objects", "flags"}`; `train` is every
other unit of the model. This tool only proposes: the folds are declared in the run's CONTRACT.md
(Step 4) after the owner has confirmed `docs/split_proposal.md`.

Models and their label source: `tomato_detector` <- `tomato_boxes`; `h2_tomato_finetune` <-
`tomato_leaf_check` (the same tray folds as the detector); `foliage_variegated` and
`foliage_non_variegated` <- `foliage_leaf_mask`, by group. Units are photos marked done.

Output: `data/labels/split_proposal.json` and one JSON line.
Use: python -m phone_analysis.split --config config/config.json
"""

import argparse
import random

from phone_analysis import common, labels, scope
from phone_analysis.common import EXIT_OK
from phone_analysis.ingest import UNKNOWN_PLANT

TOOL = "split"
MODELS = {"tomato_detector": ("tomato_boxes", None),
          "h2_tomato_finetune": ("tomato_leaf_check", None),
          "foliage_variegated": ("foliage_leaf_mask", "variegated"),
          "foliage_non_variegated": ("foliage_leaf_mask", "non_variegated")}
M1_FLAG = "m1_trained_on_this_tray"
RANDOM_LABEL = "random_photo_split"
RANDOM_CAVEAT = "near-duplicate shots of the same plant may sit on both sides; scores may be optimistic"


def units_of(config: dict, task: str, group: str | None) -> list[dict]:
    """One unit per done photo that has at least one usable object of the group (any object when group is None)."""
    params = {k: v for k, v in config["thresholds"]["centre_plant"].items() if not k.startswith("_")}
    units = []
    for answer in labels.load(config, task):
        if not answer.get("done"):
            continue
        resolved = labels.usable(answer, params, scope.analysis_mode(config, answer["photo"].get("photo_class"))[0])
        objects = [o for o in resolved["objects"] if group is None or o["group"] == group]
        if not objects and not (group is None and answer.get("no_truss_visible")):
            continue
        plant_id = answer["photo"].get("plant_id")
        units.append({"key": answer["key"], "plant_id": None if plant_id == UNKNOWN_PLANT else plant_id,
                      "tray_pos": answer["photo"].get("tray_pos"),
                      "session": answer["source"]["id"] if answer["source"]["kind"] == "phone" else None,
                      "objects": len(objects)})
    return units


def kind_of(unit: dict) -> str:
    """`plant` (identified), `tray` (a tray position, no plant identity) or `train_only`."""
    if unit["plant_id"]:
        return "plant"
    return "tray" if unit.get("tray_pos") is not None else "train_only"


def random_folds(units: list[dict], cfg: dict) -> dict:
    """Foliage: a random k-fold by photo. The photo keys are sorted, shuffled with the seed and dealt
    round-robin into k folds, so the fold list can be rebuilt from the seed and the photo list alone."""
    keys = sorted(u["key"] for u in units)
    by_key = {u["key"]: u for u in units}
    k = min(int(cfg["foliage_random"]["k"]), len(keys))
    base = {"plants": {}, "tray_positions": {}, "label": RANDOM_LABEL, "caveat": RANDOM_CAVEAT,
            "k": cfg["foliage_random"]["k"], "seed": cfg["foliage_random"]["seed"]}
    if k < 2:
        return {**base, "mode": "cannot_split" if keys else "no_validation_units", "folds": [], "train_only": keys,
                "reason": "a random k-fold needs at least 2 photos" if keys else "no finished foliage photo of this group"}
    shuffled = keys[:]
    random.Random(int(cfg["foliage_random"]["seed"])).shuffle(shuffled)
    folds = []
    for index in range(k):
        val = sorted(shuffled[index::k])
        folds.append({"fold": f"random_{index + 1}", "kind": "random_photo", "val": val, "train": sorted(set(keys) - set(val)),
                      "val_objects": sum(by_key[key]["objects"] for key in val), "flags": [RANDOM_LABEL]})
    return {**base, "mode": RANDOM_LABEL, "folds": folds, "train_only": [],
            "reason": f"foliage: random {k}-fold by photo, seed {cfg['foliage_random']['seed']}; {RANDOM_CAVEAT}"}


def propose(units: list[dict], cfg: dict) -> dict:
    """The folds of one tomato model. cfg: `thresholds.split`. (Foliage models use `random_folds`.)

    -> {"mode", "folds": [...], "train_only": [keys], "plants": {plant: objects}, "tray_positions":
        {position: objects}, "reason"}. `mode` joins the kinds of fold present with `+`:
    `tray_group_folds`, `leave_one_plant_out`; or `no_validation_units` when nothing can be validated on,
    or `cannot_split` when there is a single identified plant.
    """
    keys = [u["key"] for u in units]
    tray = [u for u in units if kind_of(u) == "tray"]
    plant = [u for u in units if kind_of(u) == "plant"]
    folds, modes, reasons = [], [], []

    def fold(name: str, kind: str, val: list[dict], flags: list[str]) -> dict:
        val_keys = sorted(u["key"] for u in val)
        return {"fold": name, "kind": kind, "val": val_keys, "train": sorted(k for k in keys if k not in set(val_keys)),
                "val_objects": sum(u["objects"] for u in val), "flags": flags}

    tray_cfg = cfg.get("tray_pos") or {}
    if tray:
        groups = tray_cfg.get("groups") or []
        m1_groups = [sorted(g) for g in tray_cfg.get("m1_trained_groups") or []]
        ungrouped = sorted({u["tray_pos"] for u in tray} - {pos for g in groups for pos in g})
        for k, group in enumerate(groups, start=1):
            val = [u for u in tray if u["tray_pos"] in group]
            if val:
                folds.append({**fold(f"tray_{k}", "tray_group", val, [M1_FLAG] if sorted(group) in m1_groups else []),
                              "tray_positions": sorted(group)})
        modes.append("tray_group_folds")
        reasons.append(f"tray photos: one fold per tray group, {sum(f['kind'] == 'tray_group' for f in folds)} folds"
                       + (f"; positions {ungrouped} are in no group and are training data only" if ungrouped else ""))

    plants = sorted({u["plant_id"] for u in plant})
    if len(plants) >= 2:
        for name in plants:
            folds.append({**fold(f"plant_{name}", "plant", [u for u in plant if u["plant_id"] == name], []), "plant_id": name})
        modes.append("leave_one_plant_out")
        reasons.append(f"{len(plants)} identified plants: folds by plant")
    elif plants:
        modes.append("cannot_split")
        reasons.append("1 identified plant: folds by plant need at least 2 plants (photos of one plant are never on both sides)")

    in_val = {k for f in folds for k in f["val"]}
    per_plant, per_pos = {}, {}
    for u in plant:
        per_plant[u["plant_id"]] = per_plant.get(u["plant_id"], 0) + u["objects"]
    for u in tray:
        per_pos[u["tray_pos"]] = per_pos.get(u["tray_pos"], 0) + u["objects"]
    if not folds and "cannot_split" not in modes:
        modes, reasons = ["no_validation_units"], ["no tray photo and no identified plant: nothing can be validated on, no score can be reported"]
    return {"mode": "+".join(modes), "folds": folds, "train_only": sorted(k for k in keys if k not in in_val),
            "plants": dict(sorted(per_plant.items())), "tray_positions": dict(sorted(per_pos.items())), "reason": "; ".join(reasons)}


def check(split: dict, units: list[dict], groups: list[list[int]] | None = None) -> list[str]:
    """Violations of the fold rule; empty when the folds are valid.

    - no photo, tray position, tray group or plant_id in the validation part of more than one fold;
    - within a fold, nothing of the validated tray group or plant is in its training part;
    - a photo without plant identity and tray position is never validated on.
    """
    by_key = {u["key"]: u for u in units}
    problems, seen_keys, seen_pos, seen_plant = [], {}, {}, {}
    group_of = {pos: tuple(sorted(g)) for g in groups or [] for pos in g}
    for f in split["folds"]:
        val, train = [by_key[k] for k in f["val"]], [by_key[k] for k in f["train"]]
        problems += [f"fold {f['fold']}: photo in both parts: {k}" for k in sorted(set(f["val"]) & set(f["train"]))]
        if f["kind"] == "random_photo":  # foliage: only "every photo in exactly one fold" applies
            for u in val:
                if u["key"] in seen_keys:
                    problems.append(f"photo validated in two folds ({seen_keys[u['key']]}, {f['fold']}): {u['key']}")
                seen_keys[u["key"]] = f["fold"]
            continue
        for u in val:
            if u["key"] in seen_keys:
                problems.append(f"photo validated in two folds ({seen_keys[u['key']]}, {f['fold']}): {u['key']}")
            seen_keys[u["key"]] = f["fold"]
            if kind_of(u) == "train_only":
                problems.append(f"fold {f['fold']}: validated photo has no plant_id and no tray position: {u['key']}")
        val_pos = {u["tray_pos"] for u in val if kind_of(u) == "tray"}
        val_units = {group_of.get(pos, (pos,)) for pos in val_pos}          # whole tray groups (or lone positions)
        for unit in sorted(val_units):
            if unit in seen_pos and seen_pos[unit] != f["fold"]:
                problems.append(f"tray positions {list(unit)} validated in two folds ({seen_pos[unit]}, {f['fold']})")
            seen_pos[unit] = f["fold"]
        covered = {pos for unit in val_units for pos in unit}
        leaked = sorted({u["tray_pos"] for u in train if kind_of(u) == "tray"} & covered)
        if leaked:
            problems.append(f"fold {f['fold']}: tray positions {leaked} are in training although their tray is validated on")
        val_plants = {u["plant_id"] for u in val if kind_of(u) == "plant"}
        for name in sorted(val_plants):
            if name in seen_plant and seen_plant[name] != f["fold"]:
                problems.append(f"plant validated in two folds ({seen_plant[name]}, {f['fold']}): {name}")
            seen_plant[name] = f["fold"]
        leaked = sorted(val_plants & {u["plant_id"] for u in train if kind_of(u) == "plant"})
        problems += [f"fold {f['fold']}: plant in training although it is validated on: {name}" for name in leaked]
    if split.get("mode") == RANDOM_LABEL:
        problems += [f"photo in no fold: {key}" for key in sorted(set(by_key) - set(seen_keys))]
    return problems


def run(args: argparse.Namespace) -> tuple[int, dict]:
    config = common.load(args.config)
    cfg = config["thresholds"]["split"]
    groups = (cfg.get("tray_pos") or {}).get("groups")
    models = {}
    for model, (task, group) in MODELS.items():
        units = units_of(config, task, group)
        split = random_folds(units, cfg) if task == "foliage_leaf_mask" else propose(units, cfg)
        models[model] = {"label_task": task, "group": group, "photos": len(units), "objects": sum(u["objects"] for u in units),
                         **split, "problems": check(split, units, groups)}
    doc = {"status": "proposed", "note": "a proposal; the owner confirms the folds before any training; no separate held-out set",
           "parameters": {k: v for k, v in cfg.items() if not k.startswith("_")}, "models": models}
    path = common.repo_path(config["paths"]["labels_root"]) / "split_proposal.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    common.write_json(path, doc)
    brief = {m: {"mode": v["mode"], "photos": v["photos"], "objects": v["objects"], "train_only_photos": len(v["train_only"]),
                 "folds": [{"fold": f["fold"], "val_photos": len(f["val"]), "val_objects": f["val_objects"], "flags": f["flags"]}
                           for f in v["folds"]],
                 "problems": v["problems"], "reason": v["reason"]} for m, v in models.items()}
    return EXIT_OK, {"split_proposal": path.as_posix(), "models": brief}


def main(argv: list[str] | None = None) -> int:
    return common.run_cli(TOOL, common.make_parser(TOOL, "Propose the cross-validation folds per model."), run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
