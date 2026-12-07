# Licences of models and data

| Item | Licence | Note |
|---|---|---|
| SAM 2 / SAM 2.1 | Apache-2.0 | free to use in a product |
| YOLO11 (Ultralytics) | AGPL-3.0 | a product needs source release or a paid Ultralytics licence |
| Roboflow `tomato_top_nonboard` v4 export (truss detector labels) | CC BY 4.0 | stated in export file; project visibility **to be confirmed** |

Model weights are never committed (`models/*.pt` is git-ignored).
The detector is called only in `homefarm_analysis/detect.py`, so it can be replaced.
