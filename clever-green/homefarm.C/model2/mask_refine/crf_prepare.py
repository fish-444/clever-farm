"""Build the CRF job (CLI addendum 2026-12-08, option a): the 49 single-plant photos, leaf boxes only.

Per leaf box: the stored points of the two CRF sources, so the Kaggle kernel can re-run SAM and keep the
probability maps the first run did not save:
  s1   = step 1 (box only)                              -> baseline + CRF
  best = steps 1-2-3, neg centres, band 0.3-0.7, k 4   -> best SAM setting (leak) + CRF; step 4 runs after CRF on the PC
The stored masks go along so the kernel can report how closely the re-run matches the first run.
Output: model2/runs/261207_inbox_refine/kaggle/ds_crf_job/{crf_job.json, refine.py, dataset-metadata.json}
"""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate as ev  # noqa: E402

BEST = "centres|0.3-0.7|4"
OUT = ev.RUN / "kaggle" / "ds_crf_job"


def main():
    job = json.load(open(ev.JOB, encoding="utf-8"))
    ims = {im["name"]: im for im in ev.single_plant(job)}
    cfg = ev.CFG["crf"]
    items = []
    for rec in ev.records(set(ims)):
        im = ims[rec["name"]]
        boxes = []
        for b, r in zip(im["L"], rec["L"]):
            boxes.append({"xyxy": b[:4], "score": b[4], "neg": r["neg"]["centres"], "band": r["band"][BEST],
                          "s1": r["s1"], "best": r["s123"][BEST]})
        items.append({"name": rec["name"], "size": rec["size"], "L": boxes})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "crf_job.json").write_text(json.dumps({
        "sam": job["sam"], "sources": {"s1": "step 1", "best": f"steps 1-2-3 {BEST}"},
        "crf_params": cfg["params"], "guard_prob": cfg["guard_prob"], "images": sorted(items, key=lambda d: d["name"])}),
        encoding="utf-8")
    shutil.copyfile(HERE / "refine.py", OUT / "refine.py")
    (OUT / "dataset-metadata.json").write_text(json.dumps({
        "title": "hfc-crf-job-261208", "id": "dolgfish/hfc-crf-job-261208", "licenses": [{"name": "other"}]}), encoding="utf-8")
    print(len(items), "photos,", sum(len(d["L"]) for d in items), "leaf boxes ->", OUT)


if __name__ == "__main__":
    main()
