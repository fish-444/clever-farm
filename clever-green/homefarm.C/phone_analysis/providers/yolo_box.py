"""Box detector loaded by its name in models/registry.json (our own trained YOLO detectors).

    YoloBox("canopy_detector_v14").detect(image) -> {"boxes": [...], "masks": [...], "img_size": (w, h)}

Boxes are `{"cls", "conf", "x1", "y1", "x2", "y2", "area", "model_name", "model_version"}` in the
pixels of the image given. Rules (COMMON rule 2, app addendum 3.3):
- a model that is not in the registry, is `unscored`, or is marked public is refused;
- the weights file must have the sha256 written in the registry;
- torch / ultralytics are imported only when the first image is detected.
"""

import hashlib
import json
from pathlib import Path

from PIL import Image

from phone_analysis.common import EXIT_BAD_CONFIG, REPO_ROOT, ToolError

REGISTRY = REPO_ROOT / "models" / "registry.json"
REFUSED_STATUS = ("unscored",)
FINAL_ROLE = "final model"          # the registry role of the file the app uses starts with this


def registry_entry(name: str, registry_path: Path = REGISTRY) -> dict:
    """The registry entry of a detector that may feed a log. Raises ToolError otherwise."""
    try:
        entries = json.loads(Path(registry_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError(EXIT_BAD_CONFIG, f"cannot read the model registry {registry_path}: {exc}") from exc
    entry = next((e for e in entries if e.get("name") == name), None)
    if entry is None:
        raise ToolError(EXIT_BAD_CONFIG, f"model {name!r} is not in the registry; public or unregistered models are refused")
    if entry.get("status") in REFUSED_STATUS or entry.get("public") or entry.get("public_untuned"):
        raise ToolError(EXIT_BAD_CONFIG, f"model {name!r} is {entry.get('status')!r} or public; it may not feed a log")
    if entry.get("task") != "detect":
        raise ToolError(EXIT_BAD_CONFIG, f"model {name!r} is not a box detector (task {entry.get('task')!r})")
    return entry


def weights_of(entry: dict, repo_root: Path = REPO_ROOT) -> Path:
    """The final-model weights file of an entry, after its sha256 has been checked."""
    chosen = next((f for f in entry.get("files", []) if str(f.get("role", "")).startswith(FINAL_ROLE)), None)
    if chosen is None:
        raise ToolError(EXIT_BAD_CONFIG, f"model {entry['name']!r} has no '{FINAL_ROLE}' file in the registry")
    path = Path(chosen["path"])
    path = path if path.is_absolute() else Path(repo_root) / path
    if not path.is_file():
        raise ToolError(EXIT_BAD_CONFIG, f"weights of {entry['name']!r} are missing: {path.as_posix()}")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != chosen.get("sha256"):
        raise ToolError(EXIT_BAD_CONFIG, f"weights of {entry['name']!r} do not match the registry sha256")
    return path


class YoloBox:
    """One registered box detector. The registry and the sha256 are checked when it is built."""

    def __init__(self, name: str, confidence: float = 0.25, registry_path: Path = REGISTRY,
                 repo_root: Path = REPO_ROOT) -> None:
        self.entry = registry_entry(name, registry_path)
        self.weights = weights_of(self.entry, repo_root)
        self.name = name
        self.version = str(self.entry.get("version", ""))
        self.confidence = confidence
        self.imgsz = int((self.entry.get("input_size") or {}).get("imgsz") or 640)
        self.info = {"name": name, "version": self.version, "status": self.entry.get("status"),
                     "classes": self.entry.get("classes"), "public_untuned": False,
                     "note": self.entry.get("note")}
        self._model = None

    def _load(self):
        if self._model is None:
            from ultralytics import YOLO      # heavy: only when an image is actually detected
            self._model = YOLO(str(self.weights))
        return self._model

    def detect(self, image: Image.Image, prompts: list[dict] | None = None) -> dict:
        result = self._load().predict(image, conf=self.confidence, imgsz=self.imgsz, verbose=False)[0]
        names = result.names
        boxes = []
        for b in (result.boxes if result.boxes is not None else []):
            x1, y1, x2, y2 = (float(v) for v in b.xyxy[0])
            boxes.append({"cls": names.get(int(b.cls[0]), self.entry["classes"][0]), "conf": float(b.conf[0]),
                          "x1": x1, "y1": y1, "x2": x2, "y2": y2, "area": (x2 - x1) * (y2 - y1),
                          "model_name": self.name, "model_version": self.version})
        return {"boxes": boxes, "masks": [None] * len(boxes), "img_size": image.size}
