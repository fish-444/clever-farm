"""Run-wide checks: no token in any written file, no Roboflow call in the code, no write under human/."""

import re
from pathlib import Path

from phone_analysis import common

TOKEN_PATTERNS = [
    re.compile(r"(?<!rf\.)(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])"),      # Kaggle legacy API key format (32 hex)
    re.compile(r"KGAT_[A-Za-z0-9]{8,}"),                                  # Kaggle API token format
    re.compile(r"api_key\s*[=:]\s*[\"']?[A-Za-z0-9_\-]{10,}", re.IGNORECASE),
    re.compile(r"\"key\"\s*:\s*\"[A-Za-z0-9]{16,}\""),
]
TEXT_SUFFIXES = {".md", ".json", ".py", ".txt", ".yaml", ".yml", ".csv", ".js", ".html", ".log"}
ROBOFLOW_CALLS = ("api.roboflow.com", "detect.roboflow.com", "infer.roboflow.com", "import roboflow", "from roboflow", "inference_sdk")


def scan_tokens(folder: Path) -> list[tuple[str, str]]:
    """-> [(file, matched text shortened)] for every token-like string in the text files under folder."""
    hits = []
    for path in Path(folder).rglob("*"):
        if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES:
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pattern in TOKEN_PATTERNS:
                for found in pattern.finditer(text):
                    hits.append((str(path), found.group(0)[:6] + "..."))
    return hits


def roboflow_calls(folder: Path) -> list[str]:
    hits = []
    for path in Path(folder).rglob("*.py"):
        if path.resolve() == Path(__file__).resolve():  # this file holds the search words themselves
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        hits += [f"{path}: {needle}" for needle in ROBOFLOW_CALLS if needle in text]
    return hits


def human_snapshot() -> dict:
    """{path: (size, mtime)} of every file under any data/labels/*/human/ folder."""
    root = common.REPO_ROOT / "data" / "labels"
    out = {}
    for folder in root.glob("**/human"):
        for path in folder.rglob("*"):
            if path.is_file():
                stat = path.stat()
                out[str(path)] = (stat.st_size, stat.st_mtime)
    return out
