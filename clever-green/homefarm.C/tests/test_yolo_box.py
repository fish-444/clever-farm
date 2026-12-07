"""phone_analysis.providers.yolo_box: which registered models may feed a log, and the sha256 check.

No inference runs here; torch / ultralytics are only imported when an image is detected.
"""

import hashlib
import json

import pytest

from phone_analysis.common import ToolError
from phone_analysis.providers import yolo_box


def write_registry(tmp_path, entries):
    path = tmp_path / "models" / "registry.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries), encoding="utf-8")
    return path


def entry(tmp_path, name="det", status="cv_only", sha=None, **over):
    weights = tmp_path / "models" / name / "final" / "last.pt"
    weights.parent.mkdir(parents=True, exist_ok=True)
    weights.write_bytes(b"not real weights " + name.encode())
    good = hashlib.sha256(weights.read_bytes()).hexdigest()
    out = {"name": name, "version": "v1", "status": status, "task": "detect", "classes": ["leaf"],
           "input_size": {"imgsz": 640},
           "files": [{"role": "final model, all images, last.pt", "path": f"models/{name}/final/last.pt", "sha256": sha or good},
                     {"role": "fold 1 last.pt (cross-validation only)", "path": "models/none.pt", "sha256": "0"}]}
    out.update(over)
    return out


def test_a_registered_scored_detector_is_accepted_without_loading_the_model(tmp_path):
    reg = write_registry(tmp_path, [entry(tmp_path)])
    det = yolo_box.YoloBox("det", confidence=0.3, registry_path=reg, repo_root=tmp_path)
    assert det.name == "det" and det.version == "v1" and det.imgsz == 640 and det.confidence == 0.3
    assert det.weights.name == "last.pt" and "final" in det.weights.parts        # the final model, not a fold
    assert det.info["status"] == "cv_only" and det.info["public_untuned"] is False
    assert det._model is None                                                     # nothing heavy loaded yet


def test_unscored_public_and_unknown_models_are_refused(tmp_path):
    reg = write_registry(tmp_path, [entry(tmp_path, "raw", status="unscored"),
                                    entry(tmp_path, "pub", public=True),
                                    entry(tmp_path, "seg", task="segment")])
    for name, word in (("raw", "unscored"), ("pub", "public"), ("seg", "not a box detector"), ("missing", "not in the registry")):
        with pytest.raises(ToolError) as err:
            yolo_box.YoloBox(name, registry_path=reg, repo_root=tmp_path)
        assert word in str(err.value), (name, str(err.value))


def test_weights_that_do_not_match_the_registry_sha256_are_refused(tmp_path):
    reg = write_registry(tmp_path, [entry(tmp_path, sha="0" * 64)])
    with pytest.raises(ToolError) as err:
        yolo_box.YoloBox("det", registry_path=reg, repo_root=tmp_path)
    assert "sha256" in str(err.value)
    gone = entry(tmp_path, "gone")
    (tmp_path / "models" / "gone" / "final" / "last.pt").unlink()
    reg = write_registry(tmp_path, [gone])
    with pytest.raises(ToolError) as err:
        yolo_box.YoloBox("gone", registry_path=reg, repo_root=tmp_path)
    assert "missing" in str(err.value)


def test_the_real_registry_gives_the_two_v14_detectors_and_refuses_h2():
    for name, cls in (("canopy_detector_v14", "canopy"), ("leaf_box_detector_v14", "leaf")):
        det = yolo_box.YoloBox(name)
        assert det.info["status"] == "cv_only" and det.info["classes"] == [cls] and det.version == "v1"
        assert det.weights.is_file() and det._model is None
    with pytest.raises(ToolError):
        yolo_box.YoloBox("h2_tomato")                 # registered, but unscored
    with pytest.raises(ToolError):
        yolo_box.YoloBox("sam2.1_hiera_base_plus")    # public model, not in the registry
