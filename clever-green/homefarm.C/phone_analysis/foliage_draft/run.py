"""Shared helpers of the foliage auto-draft run: its config, folders, the overnight log and safe writes."""

import json
from datetime import datetime
from pathlib import Path

from phone_analysis import common

CONFIG = common.REPO_ROOT / "config" / "foliage_auto_draft.json"
LABEL_SOURCE = "auto_draft"


class WouldOverwrite(RuntimeError):
    """A hard stop of the run: a step would delete or overwrite an existing file."""


def load(path: Path = CONFIG) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run_dir(cfg: dict) -> Path:
    return common.REPO_ROOT / "runs" / cfg["run_id"]


def canopy_dir(cfg: dict) -> Path:
    """Automatic canopy boxes (never `human/`)."""
    return common.REPO_ROOT / "data" / "labels" / "foliage_canopy_boxes" / "auto" / cfg["run_id"]


def tag(cfg: dict) -> str:
    """Suffix of the canopy-box version in use ("" for the first)."""
    value = cfg["canopy"].get("version_tag")
    return f"_{value}" if value else ""


def canopy_boxes_path(cfg: dict) -> Path:
    return canopy_dir(cfg) / f"canopy_boxes{tag(cfg)}.json"


def leaf_dir(cfg: dict) -> Path:
    """Automatic leaf masks and canopy groups (never `human/`)."""
    return common.REPO_ROOT / "data" / "labels" / "foliage_leaf_mask" / "auto" / cfg["run_id"]


def assert_not_human(path: Path) -> None:
    if "human" in [part.lower() for part in Path(path).parts]:
        raise PermissionError(f"this run never writes to a human/ folder: {path}")


def write_new(path: Path, data, *, text: bool = False) -> Path:
    """Write a NEW file: refuses to overwrite an existing one (hard stop) or to write under human/."""
    path = Path(path)
    assert_not_human(path)
    if path.exists():
        raise WouldOverwrite(f"would overwrite {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if text:
        path.write_text(data, encoding="utf-8", newline="\n")
    else:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return path


def log(cfg: dict, what: str, result: str) -> None:
    """One line per action in runs/<run_id>/OVERNIGHT_LOG.md (append only)."""
    path = run_dir(cfg) / "OVERNIGHT_LOG.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("# OVERNIGHT_LOG\n\n| time | what | result |\n|---|---|---|\n", encoding="utf-8", newline="\n")
    line = f"| {datetime.now():%Y-%m-%d %H:%M:%S} | {what} | {result} |\n".replace("\r", " ")
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line)
