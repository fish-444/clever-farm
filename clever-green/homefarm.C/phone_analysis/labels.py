"""Reading human answers (`data/labels/<task>/human/*.json`). Nothing in this package writes there:
only the label page's save does (COMMON rule 3).

An answer holds, per photo, the objects a human kept, drew or judged. `usable` turns one answer
into the objects that may go into a training export, each with its canopy, its group and its scope
decision.

Group (variegated / non_variegated), addendum decision A3: set **per canopy** by the owner on the label
page, for every foliage photo. A canopy object carries `canopy_group` and `group_source`
(`owner_canopy`: set on that canopy; `owner_photo_shortcut`: set with "same for the whole photo",
whose default is the photo's `group` in photos.csv). A leaf has the group of the canopy that owns it.
"""

import json
from pathlib import Path

from phone_analysis import centre_plant
from phone_analysis.common import repo_path

GROUPS = ("variegated", "non_variegated")
GROUP_SOURCES = ("owner_canopy", "owner_photo_shortcut")
# verdicts that keep an object out of a training export (the label page uses the same list)
EXCLUDED = {"reject", "merged_into", "split", "not_a_leaf"}


def human_dir(config: dict, task: str) -> Path:
    return repo_path(config["paths"]["labels_root"]) / task / "human"


def load(config: dict, task: str) -> list[dict]:
    """Every answer of the task, sorted by key. Files of another task or without a key are skipped."""
    folder = human_dir(config, task)
    answers = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("task") == task and doc.get("key"):
            answers.append(doc)
    return answers


def canopy_group(canopy: dict, photo_group: str | None) -> tuple[str | None, str | None]:
    """(group, source) of one canopy object of an answer; (None, None) while the owner has not set it."""
    group = canopy.get("canopy_group")
    if group in GROUPS:
        return group, canopy.get("group_source") if canopy.get("group_source") in GROUP_SOURCES else "owner_canopy"
    if photo_group in GROUPS:  # the whole-photo shortcut also covers a canopy that has no value of its own
        return photo_group, "owner_photo_shortcut"
    return None, None


def usable(answer: dict, params: dict, mode: str = "centre_only") -> dict:
    """The objects of one answer that count, with canopy, group and scope decision.

    -> {"canopies": [...], "objects": [...], "unjudged": n, "excluded": n, "centre_plant_flag"}.
    Every returned object is a copy with:
    - `centre_plant`: {"kept", "reason", "canopy_id", "is_centre"}, from the human canopy boxes, without
      the focus filter; `mode` is the analysis scope of this photo (`scope.analysis_mode`);
    - `group`, `group_source`: for a foliage answer, the group of the canopy that owns the object (the
      ownership rule ported from alocasia-farm); an object owned by no canopy takes the whole-photo
      shortcut; None = waiting for a group. For a tomato answer `group` is "n/a".
    A canopy copy has `canopy_group` and `group_source` resolved the same way.
    """
    live = [o for o in answer["objects"] if o.get("verdict") not in EXCLUDED]
    canopies = [o for o in live if o["cls"] == "canopy"]
    judged = [o for o in live if o["cls"] != "canopy" and o.get("verdict")]
    unjudged = sum(1 for o in live if o["cls"] != "canopy" and not o.get("verdict"))
    excluded = sum(1 for o in answer["objects"] if o.get("verdict") in EXCLUDED)

    foliage = answer["task"].startswith("foliage")
    photo_group = answer.get("photo_group") if answer.get("photo_group") in GROUPS else None
    chosen = centre_plant.select(canopies + judged, tuple(answer["img_size"]), {**params, "leaf_focus_min": 0}, mode=mode)

    def shown(decision: dict) -> dict:
        return {"kept": decision["kept"], "reason": decision["reason"], "is_centre": decision["is_centre"],
                "canopy_id": None if decision["canopy"] is None else canopies[decision["canopy"]]["id"]}

    out_canopies = []
    for canopy, decision in zip(canopies, chosen["decisions"]):
        group, source = canopy_group(canopy, photo_group) if foliage else ("n/a", None)
        out_canopies.append({**canopy, "canopy_group": group, "group_source": source, "group": group, "centre_plant": shown(decision)})
    out_objects = []
    for obj, decision in zip(judged, chosen["decisions"][len(canopies):]):
        if not foliage:
            group, source = "n/a", None
        elif decision["canopy"] is not None:
            group, source = out_canopies[decision["canopy"]]["canopy_group"], out_canopies[decision["canopy"]]["group_source"]
        else:
            group, source = (photo_group, "owner_photo_shortcut") if photo_group else (None, None)
        out_objects.append({**obj, "group": group, "group_source": source, "centre_plant": shown(decision)})
    return {"canopies": out_canopies, "objects": out_objects, "unjudged": unjudged, "excluded": excluded,
            "centre_plant_flag": chosen["flag"]}


def group_counts(config: dict) -> dict:
    """Foliage canopies of the finished answers: how many have a group and how many are waiting."""
    counts = {"set": 0, "waiting": 0, "by_group": {g: 0 for g in GROUPS}, "by_source": {s: 0 for s in GROUP_SOURCES}, "photos": 0}
    for answer in load(config, "foliage_leaf_mask"):
        if not answer.get("done"):
            continue
        counts["photos"] += 1
        photo_group = answer.get("photo_group") if answer.get("photo_group") in GROUPS else None
        for canopy in answer["objects"]:
            if canopy["cls"] != "canopy" or canopy.get("verdict") in EXCLUDED:
                continue
            group, source = canopy_group(canopy, photo_group)
            if group is None:
                counts["waiting"] += 1
            else:
                counts["set"] += 1
                counts["by_group"][group] += 1
                counts["by_source"][source] += 1
    return counts
