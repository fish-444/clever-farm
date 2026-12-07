"""The one-plant rule: keep only the plant at the image centre (COMMON section 1 and 2.1).

Credit: the rule is ported from alocasia-farm `main.py`
(https://github.com/fish-444/non-competitive, commit df594ffe2350d87c10367b1024111faea20cb1d3):
`_center`, `_span`, `_contains` (lines 775-786), `_dist_to_box`, `_covered_by`, `_nested_pairs`,
`_canopy_owner` (971-1031), steps 1-2 of `group_by_canopies_indexed` (1080-1104, here
`owner_of_each`), `_sharpness`, `_drop_out_of_focus` (1126-1157) and `focus_on_center_canopy`
(1160-1207). The logic and the default values are unchanged; names of the ported functions are
kept so that its tests run unchanged (tests/test_centre_plant_ported.py). Comments are translated.

Boxes are dicts `{"cls", "x1", "y1", "x2", "y2", "area", ...}` in image pixels, as in alocasia-farm.

New here: `select`, which reports for every object `kept`, or `dropped` with the reason, and
flags a photo without a canopy box (`no_canopy_all_counted`).
"""

import math

from PIL import Image, ImageFilter, ImageStat

# Defaults of alocasia-farm (config tag `from_alocasia_farm`). The pipeline passes the config
# values (`thresholds.centre_plant`); these are used when a caller gives none.
CANOPY_MARGIN = 0.5  # a leaf outside a canopy still belongs to it within this x its own size
CANOPY_NESTED_IN = 0.8  # a canopy covered this much by another one "sits inside" it
LEAF_FOCUS_MIN = 0.35  # a leaf less sharp than this x the sharpest one is background; 0 = off

NON_LEAF = {"object", "pot", "canopy", "background", "ruler", "marker", "tag"}
CANOPY_CLASSES = {"canopy"}

FLAG_NO_CANOPY = "no_canopy_all_counted"
# reasons of `select`
OTHER_CANOPY = "other_canopy"  # a canopy box that is not the centre plant
IN_OTHER_CANOPY = "in_other_canopy"  # the object belongs to another plant's canopy
FAR_FROM_CENTRE_CANOPY = "far_from_centre_canopy"  # in no canopy and not next to the centre one
OUT_OF_FOCUS = "out_of_focus"  # passed the position rule, dropped by the focus filter
FAR_FROM_EVERY_CANOPY = "far_from_every_canopy"  # mode all_canopies: belongs to no canopy
NOT_A_LEAF = "not_a_leaf_class"  # a pot, ruler, ...: never analysed
MODES = ("all_canopies", "centre_only")  # config `analysis.mode`


def _center(b):
    return ((b["x1"] + b["x2"]) / 2, (b["y1"] + b["y2"]) / 2)


def _span(b):
    """Size of a box: its diagonal."""
    return math.hypot(b["x2"] - b["x1"], b["y2"] - b["y1"])


def _contains(outer, x, y) -> bool:
    return outer["x1"] <= x <= outer["x2"] and outer["y1"] <= y <= outer["y2"]


def _dist_to_box(box: dict, x: float, y: float) -> float:
    """Distance from a point to a box; 0 inside."""
    dx = max(box["x1"] - x, 0.0, x - box["x2"])
    dy = max(box["y1"] - y, 0.0, y - box["y2"])
    return math.hypot(dx, dy)


def _covered_by(leaf: dict, canopy: dict) -> float:
    """Share (0-1) of the leaf box that the canopy covers."""
    ix1, iy1 = max(leaf["x1"], canopy["x1"]), max(leaf["y1"], canopy["y1"])
    ix2, iy2 = min(leaf["x2"], canopy["x2"]), min(leaf["y2"], canopy["y2"])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    return (iw * ih) / leaf["area"] if leaf["area"] > 0 else 0.0


def _nested_pairs(canopies: list[dict], nested_in: float | None = None) -> dict[int, list[int]]:
    """{index of an outer canopy: [indices of the canopies sitting inside it]}."""
    nested_in = CANOPY_NESTED_IN if nested_in is None else nested_in
    nested: dict[int, list[int]] = {}
    for i, outer in enumerate(canopies):
        for j, inner in enumerate(canopies):
            if i == j or inner["area"] >= outer["area"]:
                continue
            if _covered_by(inner, outer) >= nested_in:
                nested.setdefault(i, []).append(j)
    return nested


def _canopy_owner(leaf: dict, canopies: list[dict], inside: list[int],
                  nested: dict[int, list[int]]) -> int:
    """Which canopy owns this leaf. `inside`: indices of the canopies holding the leaf centre.

    - A canopy sitting inside another: the inner one owns the leaf, the outer one loses it.
    - Canopies side by side: the one that covers more of the leaf box (then the nearer centre).
    """
    lx, ly = _center(leaf)
    innermost = [i for i in inside if not any(j in inside for j in nested.get(i, ()))]
    pool = innermost or inside
    return max(pool, key=lambda i: (_covered_by(leaf, canopies[i]),
                                    -math.dist(_center(canopies[i]), (lx, ly))))


def owner_of_each(leaves: list[dict], canopies: list[dict], margin: float | None = None,
                  nested_in: float | None = None) -> list[int | None]:
    """The owning canopy index of every leaf, or None for a leaf that is far from every canopy.

    Steps 1-2 of alocasia-farm `group_by_canopies_indexed`: a centre inside a canopy -> its owner
    (`_canopy_owner`); a centre just outside (within margin x leaf size) -> the nearest canopy.
    """
    margin = CANOPY_MARGIN if margin is None else margin
    nested = _nested_pairs(canopies, nested_in)
    owners: list[int | None] = []
    for leaf in leaves:
        lx, ly = _center(leaf)
        inside = [i for i, c in enumerate(canopies) if _contains(c, lx, ly)]
        if inside:
            owners.append(_canopy_owner(leaf, canopies, inside, nested))
            continue
        reach = _span(leaf) * margin
        near = [i for i, c in enumerate(canopies) if _dist_to_box(c, lx, ly) <= reach]
        owners.append(min(near, key=lambda i: _dist_to_box(canopies[i], lx, ly)) if near else None)
    return owners


def _sharpness(image: Image.Image, box: dict, box_to_px: float) -> float:
    """How sharp the inside of a box is: the standard deviation of its edge strength."""
    x1, y1 = max(0, box["x1"] * box_to_px), max(0, box["y1"] * box_to_px)
    x2, y2 = min(image.width, box["x2"] * box_to_px), min(image.height, box["y2"] * box_to_px)
    if x2 - x1 < 8 or y2 - y1 < 8:
        return 0.0
    crop = image.crop((int(x1), int(y1), int(x2), int(y2))).convert("L")
    crop.thumbnail((160, 160))  # so that large and small leaves are measured alike
    return ImageStat.Stat(crop.filter(ImageFilter.FIND_EDGES)).stddev[0]


def _drop_out_of_focus(leaves: list[dict], image: Image.Image | None, box_to_px: float,
                       focus_min: float | None = None) -> list[dict]:
    """Keep the sharp leaves. When all are about equally sharp nothing is dropped."""
    focus_min = LEAF_FOCUS_MIN if focus_min is None else focus_min
    if focus_min <= 0 or image is None or len(leaves) < 2:
        return leaves
    sharp = [(_sharpness(image, b, box_to_px), b) for b in leaves]
    top = max(v for v, _ in sharp)
    if top <= 0:
        return leaves
    return [b for v, b in sharp if v >= top * focus_min]


def _decide(boxes: list[dict], det_w: float, det_h: float, image: Image.Image | None,
            box_to_px: float, margin: float, nested_in: float, focus_min: float):
    """-> (centre canopy, objects kept by position, objects kept after the focus filter)."""
    canopies = [b for b in boxes if b["cls"].lower() in CANOPY_CLASSES]
    cx, cy = det_w / 2, det_h / 2
    # the canopy holding the image centre, else the nearest of all
    holding = [c for c in canopies if _contains(c, cx, cy)]
    main = min(holding or canopies, key=lambda c: math.dist(_center(c), (cx, cy)))
    nested = _nested_pairs(canopies, nested_in)

    by_position = []
    for b in boxes:
        if b["cls"].lower() in NON_LEAF:
            continue  # other canopy and pot boxes are dropped
        lx, ly = _center(b)
        inside = [i for i, c in enumerate(canopies) if _contains(c, lx, ly)]
        if inside:
            # being inside the centre canopy is not enough: a neighbour's canopy may sit inside it
            if canopies[_canopy_owner(b, canopies, inside, nested)] is main:
                by_position.append(b)
            continue
        # in no canopy: only when it touches the centre canopy and that one is the nearest
        if (_dist_to_box(main, lx, ly) <= _span(b) * margin
                and min(canopies, key=lambda c: _dist_to_box(c, lx, ly)) is main):
            by_position.append(b)
    return main, by_position, _drop_out_of_focus(by_position, image, box_to_px, focus_min)


def focus_on_center_canopy(boxes: list[dict], det_w: float, det_h: float,
                           image: Image.Image | None = None, box_to_px: float = 1.0,
                           margin: float | None = None, nested_in: float | None = None,
                           focus_min: float | None = None) -> list[dict]:
    """For a single-plant photo: keep the centre canopy and the leaves that belong to it.

    Without a canopy there is nothing to choose by, so everything is returned unchanged.
    """
    if not any(b["cls"].lower() in CANOPY_CLASSES for b in boxes):
        return boxes
    main, _, focused = _decide(boxes, det_w, det_h, image, box_to_px,
                               CANOPY_MARGIN if margin is None else margin,
                               CANOPY_NESTED_IN if nested_in is None else nested_in,
                               LEAF_FOCUS_MIN if focus_min is None else focus_min)
    return [main] + focused


def as_box(cls: str, xyxy) -> dict:
    """A box dict of this module from `[x1, y1, x2, y2]`."""
    x1, y1, x2, y2 = (float(v) for v in xyxy)
    return {"cls": cls, "x1": x1, "y1": y1, "x2": x2, "y2": y2, "area": max(0.0, x2 - x1) * max(0.0, y2 - y1)}


def select(objects: list[dict], img_size: tuple[int, int], params: dict | None = None,
           image: Image.Image | None = None, mode: str = "centre_only") -> dict:
    """Give every object of one photo its plant (canopy) and decide what is analysed (both crops).

    objects: dicts with `cls` (`canopy`, or anything else for a leaf / leaflet / truss) and `box`
    `[x1, y1, x2, y2]` in image pixels (the bounding box of the mask, for a mask).
    params: `canopy_margin`, `canopy_nested_in`, `leaf_focus_min` (config `thresholds.centre_plant`).
    mode (config `analysis.mode`, decision C19):
    - `centre_only`: only the plant at the image centre is analysed (the deployed behaviour);
    - `all_canopies`: every canopy found is analysed as its own plant (the default while developing).
    Which canopy owns a leaf is the same in both modes (`owner_of_each`, i.e. `_canopy_owner`), and so
    is the focus filter, applied within each plant. So the `centre_only` result is exactly the
    `all_canopies` result restricted to `is_centre`.

    Returns `{"canopy": index of the centre canopy or None, "flag": None or "no_canopy_all_counted",
    "mode": mode, "decisions": [...]}`; one decision per object, in order:
    `{"kept": bool, "reason": None or str, "canopy": index of the owning canopy object or None,
    "is_centre": bool}`. A photo without a canopy is counted whole: everything kept, `is_centre` true.
    """
    if mode not in MODES:
        raise ValueError(f"analysis mode must be one of {MODES}, got {mode!r}")
    params = params or {}
    margin = params.get("canopy_margin", CANOPY_MARGIN)
    nested_in = params.get("canopy_nested_in", CANOPY_NESTED_IN)
    focus_min = params.get("leaf_focus_min", LEAF_FOCUS_MIN)
    boxes = [as_box(o["cls"], o["box"]) for o in objects]
    canopy_at = [i for i, b in enumerate(boxes) if b["cls"].lower() in CANOPY_CLASSES]
    if not canopy_at:  # nothing to choose by: the whole photo is counted, and flagged
        return {"canopy": None, "flag": FLAG_NO_CANOPY, "mode": mode,
                "decisions": [{"kept": True, "reason": None, "canopy": None, "is_centre": True} for _ in boxes]}

    canopies = [boxes[i] for i in canopy_at]
    cx, cy = img_size[0] / 2, img_size[1] / 2
    # the centre plant: the canopy holding the image centre, else the nearest of all (as alocasia-farm)
    holding = [k for k, c in enumerate(canopies) if _contains(c, cx, cy)]
    main = min(holding or range(len(canopies)), key=lambda k: math.dist(_center(canopies[k]), (cx, cy)))
    leaf_at = [i for i, b in enumerate(boxes) if b["cls"].lower() not in NON_LEAF]
    owners = dict(zip(leaf_at, owner_of_each([boxes[i] for i in leaf_at], canopies, margin, nested_in)))
    in_focus = set()
    for k in range(len(canopies)):  # the focus filter compares the leaves of one plant with each other
        members = [i for i in leaf_at if owners[i] == k]
        sharp = _drop_out_of_focus([boxes[i] for i in members], image, 1.0, focus_min)
        in_focus |= {i for i in members if any(boxes[i] is b for b in sharp)}

    decisions = []
    for i, b in enumerate(boxes):
        if i in canopy_at:
            is_centre = canopy_at.index(i) == main
            kept = is_centre or mode == "all_canopies"
            decisions.append({"kept": kept, "reason": None if kept else OTHER_CANOPY, "canopy": i, "is_centre": is_centre})
            continue
        owner = owners.get(i)
        is_centre = owner == main
        counted = owner is not None if mode == "all_canopies" else is_centre
        if i not in owners:
            kept, reason = False, NOT_A_LEAF
        elif counted and i in in_focus:
            kept, reason = True, None
        elif counted:
            kept, reason = False, OUT_OF_FOCUS
        elif mode == "all_canopies":
            kept, reason = False, FAR_FROM_EVERY_CANOPY
        elif any(_contains(c, *_center(b)) for c in canopies):
            kept, reason = False, IN_OTHER_CANOPY
        else:
            kept, reason = False, FAR_FROM_CENTRE_CANOPY
        decisions.append({"kept": kept, "reason": reason, "canopy": None if owner is None else canopy_at[owner],
                          "is_centre": is_centre})
    return {"canopy": canopy_at[main], "flag": None, "mode": mode, "decisions": decisions}
