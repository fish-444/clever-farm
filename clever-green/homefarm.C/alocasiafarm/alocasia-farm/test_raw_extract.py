"""FARM_RAW_EXTRACT switch (no models, no network): python test_raw_extract.py

  · default off: a scan gets no raw_extract key and nothing is queued or written
  · on: the photo is saved at its original bytes, one job is queued with the tier, the plant gets the paths at once
  · tomato photos are never queued
"""

import os
import tempfile

os.environ["FARM_DB"] = ""
os.environ["PHOTO_DIR"] = ""

import homefarm_ext
from providers import raw_extract

RAW = b"\xff\xd8 not a real photo"
KEYS = (raw_extract.MODE_ENV, raw_extract.TIER_ENV, raw_extract.DIR_ENV, "FARM_ENGINE")


def _scan(env: dict, crop="alocasia"):
    """One analyze() call under env -> (metrics, queued jobs, files under the job root)."""
    saved, calls = {k: os.environ.pop(k, None) for k in KEYS}, []
    run = raw_extract.RUN
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update({raw_extract.DIR_ENV: tmp, **env})
        raw_extract.RUN = lambda job, photo, tier: calls.append((job, open(photo, "rb").read(), tier))
        try:
            metrics = homefarm_ext.analyze(RAW, crop, lambda raw: {"leaf_count": 1})
            raw_extract._JOBS.join()
            return metrics, calls, [f for _, _, fs in os.walk(tmp) for f in fs]
        finally:
            raw_extract.RUN = run
            for k, v in saved.items():
                os.environ.pop(k, None)
                if v is not None:
                    os.environ[k] = v


def test_default_off_adds_nothing():
    metrics, calls, files = _scan({})
    assert metrics == {"leaf_count": 1} and not calls and not files, (metrics, calls, files)


def test_on_queues_the_original_photo_and_returns_paths():
    metrics, calls, files = _scan({raw_extract.MODE_ENV: "on", raw_extract.TIER_ENV: "extended"})
    info = metrics["raw_extract"]
    assert metrics["leaf_count"] == 1 and info["tier"] == "extended", metrics
    assert calls == [(info["dir"], RAW, "extended")] and files == ["photo.jpg"], (calls, files)
    assert info["record"].startswith(info["dir"]) and info["record"].endswith(os.path.join("extended", "raw.json")), info


def test_on_never_queues_tomato():
    saved = homefarm_ext.analyze_tomato
    homefarm_ext.analyze_tomato = lambda raw, plant: {"analysed_at": "2026-12-06 00:00:00"}
    try:
        metrics, calls, files = _scan({raw_extract.MODE_ENV: "on"}, crop="tomato")
    finally:
        homefarm_ext.analyze_tomato = saved
    assert "raw_extract" not in metrics and not calls and not files, (metrics, calls, files)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ✔ {t.__name__}")
    print(f"\n{len(tests)}개 통과")
