"""Which plants of a photo are analysed: the analysis scope (addendum of 2026-11-23, decision A4).

Config `analysis`:
- `mode_by_class`: the scope for deployment, by photo class. Individual photos (`tomato_individual`,
  `foliage_individual`) -> `centre_only`; whole photos (`tomato_whole`, `foliage_whole`) -> `all_canopies`.
- `dev_override`: while developing, one scope for every class (`all_canopies`); null switches it off.
- `--mode` on a tool's command line overrides both.

A photo whose class is not known (no `photo_class` in photos.csv, a Roboflow image) falls back to
`centre_only` when nothing overrides it, the rule of the original flow, and the source says so.
The scope only decides what is kept; which canopy owns a leaf is the same rule in every scope
(`centre_plant.select`).
"""

from phone_analysis.centre_plant import MODES
from phone_analysis.common import EXIT_BAD_CONFIG, ToolError

PHOTO_CLASSES = ("tomato_individual", "tomato_whole", "foliage_individual", "foliage_whole")
CROP_OF_CLASS = {"tomato_individual": "tomato", "tomato_whole": "tomato", "foliage_individual": "foliage", "foliage_whole": "foliage"}
FALLBACK = "centre_only"
SNAPSHOT_CLASSES = ("foliage_whole",)  # decision A5: analysed photo by photo, no plant identity across photos
SNAPSHOT_REASON = "snapshot_no_plant_id"


def analysis_mode(config: dict, photo_class: str | None, override: str | None = None) -> tuple[str, str]:
    """-> (mode, where it came from: `cli` | `dev_override` | `mode_by_class` | `photo_class_unknown`)."""
    analysis = config["analysis"]
    if override:
        if override not in MODES:
            raise ToolError(EXIT_BAD_CONFIG, f"--mode must be one of {MODES}, got {override!r}")
        return override, "cli"
    if analysis.get("dev_override"):
        return analysis["dev_override"], "dev_override"
    if photo_class in analysis["mode_by_class"]:
        return analysis["mode_by_class"][photo_class], "mode_by_class"
    return FALLBACK, "photo_class_unknown"


def describe(config: dict, override: str | None = None) -> dict:
    """The scope settings in force, for a CONTRACT.md or a report."""
    return {"cli_mode": override, "dev_override": config["analysis"].get("dev_override"),
            "mode_by_class": config["analysis"]["mode_by_class"], "fallback_when_class_unknown": FALLBACK}


def is_snapshot(photo_class: str | None) -> bool:
    return photo_class in SNAPSHOT_CLASSES


def leaf_model(crop: str | None, canopy_group: str | None) -> str | None:
    """The model whose leaf masks a canopy gets (decision A3: chosen per canopy).

    Tomato: `h2_tomato`. Foliage: `foliage_variegated` or `foliage_non_variegated` by the canopy's group;
    a foliage canopy without a group gets no leaf model (None)."""
    if crop == "tomato":
        return "h2_tomato"
    if crop == "foliage" and canopy_group in ("variegated", "non_variegated"):
        return f"foliage_{canopy_group}"
    return None
