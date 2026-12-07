"""Shared parts of the sort tools: classes, sort config, CSV helpers.

Separation rule (COMMON rule 3): proposals live in data/sorted/proposals.csv; human answers live
only in data/sorted/human/labels.json, which is written by the review page and never by Python.
"""

import csv
import json
from pathlib import Path

from phone_analysis.common import EXIT_BAD_CONFIG, ToolError, repo_path

CLASSES = ["tomato_individual", "tomato_whole", "foliage_individual", "foliage_whole", "other"]
HUMAN_CHOICES = [*CLASSES, "unsure"]  # keys 1-6 on the review page
EXCLUDED_VIDEO = "excluded_video"

SOURCES_PATH = Path("config/sort_sources.json")
PROMPTS_PATH = Path("config/sort_prompts.json")


def load_json(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError(EXIT_BAD_CONFIG, f"cannot read {path}: {exc}") from exc


def load_sources(path: Path = SOURCES_PATH) -> dict:
    cfg = load_json(repo_path(path))
    for key in ("output_root", "sources", "image_ext", "video_ext", "preview_px"):
        if key not in cfg:
            raise ToolError(EXIT_BAD_CONFIG, f"{path}: missing '{key}'")
    for src in cfg["sources"]:
        for key in ("rule", "rule_proposal"):
            if src.get(key) not in (None, *CLASSES):
                raise ToolError(EXIT_BAD_CONFIG, f"{path}: bad {key} in source {src.get('name')}")
        if src.get("rule") and src.get("rule_proposal"):
            raise ToolError(EXIT_BAD_CONFIG, f"{path}: {src.get('name')} has rule and rule_proposal")
        if src.get("enabled") and not src.get("path"):
            raise ToolError(EXIT_BAD_CONFIG, f"{path}: source {src.get('name')} has no path")
    return cfg


def sorted_dir(cfg: dict) -> Path:
    return repo_path(cfg["output_root"])


def inventory_path(cfg: dict) -> Path:
    return sorted_dir(cfg) / "inventory.csv"


def proposals_path(cfg: dict) -> Path:
    return sorted_dir(cfg) / "proposals.csv"


def manifest_path(cfg: dict) -> Path:
    return sorted_dir(cfg) / "manifest.csv"


def previews_dir(cfg: dict) -> Path:
    return sorted_dir(cfg) / "previews"


def human_labels_path(cfg: dict) -> Path:
    return sorted_dir(cfg) / "human" / "labels.json"


def read_csv(path: Path) -> list[dict]:
    if not Path(path).exists():
        raise ToolError(EXIT_BAD_CONFIG, f"missing {path}; run the earlier sort step first")
    with open(path, newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


VIEWS = ["top", "side"]  # capture direction of a tomato_individual photo (keys T / S)


def read_human_views(cfg: dict) -> dict[str, str]:
    """The owner's capture-direction marks {file_id: 'top'|'side'}. Read only."""
    path = human_labels_path(cfg)
    views = load_json(path).get("views", {}) if path.exists() else {}
    bad = {k: v for k, v in views.items() if v not in VIEWS}
    if bad:
        raise ToolError(EXIT_BAD_CONFIG, f"{path}: unknown view in {list(bad)[:3]}")
    return views


def read_human_labels(cfg: dict) -> dict[str, str]:
    """The owner's answers {file_id: class or 'unsure'}. Read only; an absent file means none yet."""
    path = human_labels_path(cfg)
    if not path.exists():
        return {}
    labels = load_json(path).get("labels", {})
    bad = {k: v for k, v in labels.items() if v not in HUMAN_CHOICES}
    if bad:
        raise ToolError(EXIT_BAD_CONFIG, f"{path}: unknown class in {list(bad)[:3]}")
    return labels
