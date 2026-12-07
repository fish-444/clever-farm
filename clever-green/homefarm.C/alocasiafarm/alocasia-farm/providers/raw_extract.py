"""Raw-value extraction of an Alocasia photo (homefarm.C model2/raw_extract), run in the background (decision C47).

    FARM_RAW_EXTRACT=on|off             default off: nothing is queued, nothing is added to a plant
    FARM_RAW_EXTRACT_TIER=core|extended default core
    FARM_RAW_EXTRACT_DIR                where job folders go (default DEFAULT_DIR, outside OneDrive)

submit() saves the photo at its original size into a new job folder, queues it and returns the paths at once; the
scan never waits. One job at a time. The record exists when `record` exists; a failure is in the job's log.txt.
Values in the record are proposals (see model2/CONTRACT.md); the app only keeps the path.
"""

import os
import queue
import subprocess
import sys
import threading
import time
import uuid

from .phone_analysis import homefarm_root

MODE_ENV, TIER_ENV, DIR_ENV = "FARM_RAW_EXTRACT", "FARM_RAW_EXTRACT_TIER", "FARM_RAW_EXTRACT_DIR"
DEFAULT_DIR = "C:/homefarm_data/homefarm_c_work/raw_extract"
_JOBS: queue.Queue = queue.Queue()
_WORKER = None


def mode() -> str:
    return "on" if os.environ.get(MODE_ENV, "off").strip().lower() == "on" else "off"


def tier() -> str:
    return "extended" if os.environ.get(TIER_ENV, "core").strip().lower() == "extended" else "core"


def out_root() -> str:
    return os.environ.get(DIR_ENV, "").strip() or DEFAULT_DIR


def _run(job: str, photo: str, tier_: str) -> None:
    # shortcut: one process per photo reloads the models each time (frees ~3 GB between scans); keep a worker process if scans get frequent
    root = homefarm_root()
    with open(os.path.join(job, "log.txt"), "wb") as log:
        subprocess.run([sys.executable, "-I", "-X", "utf8", "-W", "ignore", os.path.join(root, "model2", "raw_extract", "batch.py"),
                        "--out", job, "--tier", tier_, photo], cwd=root, stdout=log, stderr=subprocess.STDOUT)


RUN = _run          # tests replace this


def _work() -> None:
    while True:
        args = _JOBS.get()
        try:
            RUN(*args)
        except Exception:       # a failed extraction never stops the app
            pass
        finally:
            _JOBS.task_done()


def submit(raw: bytes) -> dict:
    """Photo bytes -> {"dir", "record", "tier", "queued_at"}. Returns at once; jobs still queued when the app closes are not run."""
    global _WORKER
    tier_ = tier()
    job = os.path.join(out_root(), time.strftime("%y%m%d_%H%M%S_") + uuid.uuid4().hex[:8])
    os.makedirs(job)
    ext = ".png" if raw[:4] == b"\x89PNG" else ".heic" if raw[4:8] == b"ftyp" else ".jpg"
    photo = os.path.join(job, "photo" + ext)
    with open(photo, "wb") as f:
        f.write(raw)
    if _WORKER is None or not _WORKER.is_alive():
        _WORKER = threading.Thread(target=_work, daemon=True)
        _WORKER.start()
    _JOBS.put((job, photo, tier_))
    return {"dir": job, "record": os.path.join(job, "photos", "photo", tier_, "raw.json"), "tier": tier_,
            "queued_at": time.strftime("%Y-%m-%d %H:%M:%S")}
