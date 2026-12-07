"""Kaggle folders of this run: flat training datasets (train_manifest.json + files) and kernel folders.

Nothing here talks to Kaggle; `kaggle datasets create` / `kaggle kernels push` are run by the operator
(this run: the session itself, owner decision 0.1). Every slug starts with `hfc-fd-` and is private.
"""

import hashlib
import json
from pathlib import Path

from PIL import Image

from phone_analysis.foliage_draft import run

KERNEL_DIR = Path(__file__).with_name("kaggle")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def shrink_save(image: Image.Image, out: Path, long_side: int, quality: int = 95) -> tuple[int, int]:
    scale = min(1.0, long_side / max(image.size))
    small = image if scale == 1.0 else image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
    run.assert_not_human(out)
    if out.exists():
        raise run.WouldOverwrite(f"would overwrite {out}")
    small.convert("RGB").save(out, quality=quality)
    return small.size


def write_dataset_meta(folder: Path, cfg: dict, slug: str) -> str:
    dataset_id = f"{cfg['kaggle']['username']}/{slug}"
    run.write_new(folder / "dataset-metadata.json", {"title": slug, "id": dataset_id, "licenses": [{"name": "other"}]})
    return dataset_id


def write_kernel(folder: Path, cfg: dict, slug: str, template: str, header: dict, datasets: list[str]) -> str:
    """A kernel folder: the template script with constants prepended, and kernel-metadata.json (T4, internet on)."""
    code = "".join(f"{key} = {value!r}\n" for key, value in header.items()) + (KERNEL_DIR / template).read_text(encoding="utf-8")
    run.write_new(folder / "kernel.py", code, text=True)
    kernel_id = f"{cfg['kaggle']['username']}/{slug}"
    run.write_new(folder / "kernel-metadata.json", {
        "id": kernel_id, "title": slug, "code_file": "kernel.py", "language": "python", "kernel_type": "script",
        "is_private": True, "enable_gpu": True, "enable_tpu": False, "enable_internet": True,
        "dataset_sources": datasets, "kernel_sources": [], "competition_sources": [], "model_sources": [],
        "machine_shape": cfg["kaggle"]["machine_shape"]})
    return kernel_id


def manifest_entry(folder: Path, name: str) -> dict:
    return {"name": name, "sha256": sha256(folder / f"{name}.jpg"), "label_sha256": sha256(folder / f"{name}.txt")}


def write_train_manifest(folder: Path, doc: dict) -> None:
    run.write_new(folder / "train_manifest.json", {"schema": "hfc-yolo-train-1", **doc})


def dump(path: Path, data) -> None:
    run.write_new(path, data)


def load_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
