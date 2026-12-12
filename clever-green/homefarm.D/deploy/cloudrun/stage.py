"""Make the Docker build folder for the registration-release scan server.

    python deploy/cloudrun/stage.py --c-path <homefarm.C checkout> --models <CG_MODELS_DIR> --out <folder outside OneDrive>

Copies only what the image needs, so the build never walks OneDrive or follows the homefarm.C link:
  app/api/         the server modules (API_FILES), requirements-reg.txt
  app/c/phone_analysis/   the two shared modules the shape step imports (C_FILES)
  models/          the weights of the roles in use + a manifest with only those entries (sha256 checked while copying)
  Dockerfile, .dockerignore
--with-v14 also ships the canopy v14 weights so SCAN_FINDER=v14 keeps working. No keys, no .env, no data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

API = Path(__file__).resolve().parents[2] / "api"
# measure_route.py is imported for its request model and c_path(); its SAM / Roboflow code loads only in the full release.
API_FILES = ["__init__.py", "run_server.py", "run_stub.py", "scan_engine.py", "scan_stub.py", "shape_route.py",
             "supabase_auth.py", "measure_route.py", "requirements-reg.txt"]
C_FILES = ["phone_analysis/__init__.py", "phone_analysis/shape_suggest.py"]
ROLES = ["plant_finder", "shape_embed", "shape_probe"]


def sha(path: Path) -> str:
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def model_files(entry: dict) -> dict:
    """{path relative to the models dir: sha256} for one manifest entry."""
    if "dir" in entry:
        return {f"{entry['dir']}/{name}": digest for name, digest in entry["files"].items()}
    return {entry["file"]: entry["sha256"]}


def stage(c_path: Path, models: Path, out: Path, with_v14: bool = False) -> dict:
    if "onedrive" in str(out.resolve()).lower():
        raise SystemExit("--out must be outside OneDrive (weights never go there)")
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"--out is not empty: {out}")
    roles = ROLES + (["canopy"] if with_v14 else [])
    manifest = json.loads((models / "manifest.json").read_text(encoding="utf-8"))
    entries = [e for e in manifest["models"] if e.get("role") in roles]
    missing = set(roles) - {e["role"] for e in entries}
    if missing:
        raise SystemExit(f"manifest has no entry for {sorted(missing)}")
    for name in API_FILES:
        (out / "app/api").mkdir(parents=True, exist_ok=True)
        shutil.copy2(API / name, out / "app/api" / name)
    for name in C_FILES:
        (out / "app/c" / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(c_path / name, out / "app/c" / name)
    size = 0
    for e in entries:
        for rel, digest in model_files(e).items():
            (out / "models" / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(models / rel, out / "models" / rel)
            if sha(out / "models" / rel) != digest:  # the copy is what ships, so the copy is checked
                raise SystemExit(f"weights do not match the manifest sha256: {rel}")
            size += (models / rel).stat().st_size
        if e["role"] == "shape_probe":  # its settings file only, by name: nothing else from the folder
            settings = (models / e["file"]).with_name("shape_suggester.json")
            if settings.is_file():
                shutil.copy2(settings, out / "models" / Path(e["file"]).parent / settings.name)
    (out / "models/manifest.json").write_text(
        json.dumps({**manifest, "models": entries}, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.copy2(API / "Dockerfile", out / "Dockerfile")
    shutil.copy2(API / ".dockerignore", out / ".dockerignore")
    return {"roles": roles, "weights_mb": round(size / 1e6), "files": sorted(str(p.relative_to(out)).replace("\\", "/")
                                                                               for p in out.rglob("*") if p.is_file())}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--c-path", type=Path, required=True)
    ap.add_argument("--models", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--with-v14", action="store_true")
    a = ap.parse_args()
    json.dump(stage(a.c_path, a.models, a.out, a.with_v14), sys.stdout, ensure_ascii=False, indent=1)
