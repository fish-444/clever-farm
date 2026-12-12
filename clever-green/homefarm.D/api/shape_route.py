"""POST /v1/scan/{scan_id}/shapes: shape top-3 per confirmed box (registration release, shape step after the count check).

The inference is the shared homefarm.C code (phone_analysis/shape_suggest.py, through HOMEFARM_C_PATH). Two entries of
CG_MODELS_DIR/manifest.json are needed, every file checked against its sha256 (D68): role "shape_probe" (one file) and
role "shape_embed" (BioCLIP 2: "dir" + "files" {name: sha256}). Local files only, no download. A missing or wrong file
never stops a scan: the answer says shape_status "model_missing" and every shape is null. No fake shapes.
"""

from __future__ import annotations

import hashlib
import json
import sys
import threading
from pathlib import Path
from typing import List, Optional

from PIL import Image
from pydantic import BaseModel, Field

from api.measure_route import c_path

MAX_BOXES = 99
EMBED_CHUNK = 16  # boxes per BioCLIP 2 pass: keeps a 99-box photo inside the 4 GiB container (not a tuned value)


class ShapeBox(BaseModel):
    item_id: str = Field(min_length=1, max_length=32)
    box: List[float] = Field(min_length=4, max_length=4)  # finite: checked in the route (a NaN 422 cannot be written as JSON)


class ShapeRequest(BaseModel):
    photo_path: str = Field(min_length=1, max_length=512)
    items: List[ShapeBox] = Field(max_length=MAX_BOXES)


def _entry(models_dir: Optional[str], role: str = "shape_probe") -> Optional[dict]:
    if not models_dir:
        return None
    f = Path(models_dir) / "manifest.json"
    if not f.is_file():
        return None
    try:  # a broken manifest = no shapes, never a server that does not start
        entries = json.loads(f.read_text(encoding="utf-8")).get("models", [])
        return next((e for e in entries if e.get("role") == role), None)
    except (OSError, ValueError, AttributeError):
        return None


class Shapes:
    """Loads on the first request. ``suggester`` replaces the real one in tests."""

    def __init__(self, models_dir: Optional[str], suggester=None):
        self.models_dir = models_dir
        self._suggester = suggester
        self._error: Optional[str] = None
        self._last_error: Optional[str] = None  # the latest failed request, after a good load
        self._lock = threading.Lock()
        entry = _entry(models_dir)
        self.name = f"{entry['name']} {entry.get('version', '')}".strip() if entry else None

    def _load(self):
        entry, embed = _entry(self.models_dir), _entry(self.models_dir, "shape_embed")
        if entry is None or embed is None:
            raise FileNotFoundError("the manifest needs a shape_probe and a shape_embed entry")
        f, model_dir = Path(self.models_dir) / entry["file"], Path(self.models_dir) / embed["dir"]
        for path, sha in [(f, entry["sha256"]), *((model_dir / n, s) for n, s in embed["files"].items())]:
            if not path.is_file():
                raise FileNotFoundError(f"weights missing: {path.name}")
            with open(path, "rb") as fh:  # streamed: the embedding weights are 1.7 GB
                if hashlib.file_digest(fh, "sha256").hexdigest() != sha:
                    raise ValueError(f"weights do not match the manifest sha256: {path.name}")
        root = str(c_path())
        if root not in sys.path:
            sys.path.append(root)
        from phone_analysis.shape_suggest import ShapeSuggester

        s = ShapeSuggester(f, model_dir=model_dir)
        s.suggest(Image.new("RGB", (8, 8)), [[0, 0, 8, 8]])  # loads BioCLIP 2 now (preload "block", D127) and proves it runs
        return s

    def ready(self):
        with self._lock:
            if self._suggester is None and self._error is None:
                try:
                    self._suggester = self._load()
                except Exception as exc:  # any failure = no shapes, the scan is unaffected
                    self._error = str(exc)
            return self._suggester

    def answer(self, scan_id: str, image, items: List[ShapeBox]) -> dict:
        s = self.ready()
        if s is not None:
            boxes = [it.box for it in items]
            try:
                found = [r for i in range(0, len(boxes), EMBED_CHUNK) for r in s.suggest(image, boxes[i:i + EMBED_CHUNK])]
            except Exception as exc:  # e.g. out of memory: no shapes this time, the scan is unaffected
                self._last_error = str(exc)
            else:
                out = [{"item_id": it.item_id, **r} for it, r in zip(items, found)]
                return {"scan_id": scan_id, "shape_model": self.name or "shape_probe", "shape_status": "ok", "items": out}
        out = [{"item_id": it.item_id, "shape_top3": [], "shape_auto": None} for it in items]
        return {"scan_id": scan_id, "shape_model": None, "shape_status": "model_missing", "items": out}

    def describe(self) -> dict:
        return {"model": self.name, "loaded": self._suggester is not None, "error": self._error or self._last_error}
