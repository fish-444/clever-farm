"""Report of the two box detectors trained on the v14 human labels (owner direction change 2026-11-24).

Reads the fold metrics, the 267-photo predictions and the dataset summaries; writes runs/<run_id>/BOX_MODELS_REPORT.md
(Korean). Fold scores come from human labels, so they are real scores for these detectors (one device, one place,
random split by image).

Use: python -m phone_analysis.foliage_draft.box_report
"""

import json

import numpy as np

from phone_analysis import common
from phone_analysis.foliage_draft import checks, kernels, run

MODELS = {"canopy": ("canopy_detector_v14", "canopy", "outputs/canopy_cv"), "leaf": ("leaf_box_detector_v14", "leaf", "outputs/leafbox_cv")}


def fold_scores(rdir, folder, cls):
    out = {}
    for weight in ("last.pt", "best.pt"):
        rows = []
        for k in range(1, 6):
            path = rdir / folder / f"fold_{k}" / "val_metrics.json"
            if path.is_file():
                m = kernels.load_json(path)["scores"][weight]["own_val"][cls]
                rows.append((m["ap50"], m["ap50_95"]))
        if rows:
            a50, a95 = np.array([r[0] for r in rows]), np.array([r[1] for r in rows])
            out[weight] = {"folds": len(rows), "ap50": [round(float(v), 3) for v in a50], "ap50_95": [round(float(v), 3) for v in a95],
                           "ap50_mean": float(a50.mean()), "ap50_min": float(a50.min()), "ap50_max": float(a50.max()),
                           "ap50_95_mean": float(a95.mean()), "ap50_95_min": float(a95.min()), "ap50_95_max": float(a95.max())}
    return out


def applied(name):
    path = common.REPO_ROOT / "models" / name / "v0.1_human_v14" / "final" / "predictions_photos.json"
    if not path.is_file():
        return None
    preds = kernels.load_json(path)["photos"]
    n = [len(v) for v in preds.values()]
    return {"photos": len(n), "boxes": sum(n), "none": sum(1 for x in n if x == 0), "median": sorted(n)[len(n) // 2], "max": max(n)}


def main():
    cfg = run.load()
    rdir = run.run_dir(cfg)
    match = kernels.load_json(rdir / "canopy_v14_match.json")
    leaf = kernels.load_json(rdir / "leafbox_v14_summary.json")
    seen = sum(1 for m in match["matches"] if m["file_id"])
    L = ["# 상자 검출 모델 2개 — v14 사람 라벨 (2026-11-24)", "",
         "소유자 방향 변경(13:00경)에 따라 **박스 검출 모델 2개만** 진행했습니다. 둘 다 Roboflow \"Find old, leaf, and others\" v14 내보내기(사람 라벨, 이미지 175장)로 학습했습니다.",
         "점수는 사람 라벨 기준이라 이 두 모델에는 **실제 점수**입니다. 다만 한 기기·한 장소이고, 사진 단위 무작위 5겹(seed 42)입니다.", "",
         "## 1. 5겹 점수 (각 겹의 검증 이미지 35장, last.pt)", "",
         "| 모델 | 클래스 | mAP50 평균 (최소–최대) | AP50-95 평균 (최소–최대) | 겹별 mAP50 | best.pt mAP50 평균 |", "|---|---|---|---|---|---|"]
    for key, (name, cls, folder) in MODELS.items():
        s = fold_scores(rdir, folder, cls)
        if "last.pt" not in s:
            L.append(f"| {name} | {cls} | 아직 없음 | | | |")
            continue
        a, b = s["last.pt"], s.get("best.pt", {})
        L.append(f"| `{name}` | {cls} | {a['ap50_mean']:.3f} ({a['ap50_min']:.3f}–{a['ap50_max']:.3f}) | {a['ap50_95_mean']:.3f} ({a['ap50_95_min']:.3f}–{a['ap50_95_max']:.3f}) | "
                 f"{', '.join(f'{v:.3f}' for v in a['ap50'])} | {b.get('ap50_mean', float('nan')):.3f} |")
    L += ["", "- last.pt = 80 epoch 마지막 가중치(검증 이미지로 고르지 않음). best.pt는 Ultralytics가 그 겹의 검증 이미지로 고른 것이라 조금 낙관적이어서 참고로만 적었습니다.",
          "- 설정: YOLO11s detect(공개 COCO 가중치에서 시작), canopy imgsz 1024 / leaf imgsz 1280, 80 epoch, batch 8, seed 42, T4 fp16(AMP). 증강은 뒤집기·회전 15°·크기·이동·mosaic·HSV 흔들기(학습 이미지만).", "",
          "## 2. 라벨 개수 (v14 내보내기)", "",
          f"- 이미지 175장(train 135 / valid 20 / test 20 — 이 분할은 쓰지 않고 5겹으로 다시 나눔). 프로젝트 화면 집계는 canopy 751, **내보내기는 753**(소유자 지시로 753 기준).",
          f"- canopy: 753개 중 크기 0에 가까운 1개(1.7×5 px, IMG_7170)를 빼고 752개.",
          f"- 잎(합치기 전): **leaf {leaf['counts_before_merge'].get('leaf')}, old {leaf['counts_before_merge'].get('old')}, shoot {leaf['counts_before_merge'].get('shoot')}** → 클래스 하나 `leaf`. "
          f"크기 0에 가까운 leaf {leaf['counts_before_merge'].get('degenerate_leaf', 0)}개를 빼고 {leaf['boxes_kept']}개. 원래 단계는 상자마다 `leafbox_attributes.json` 에 남김. pot 1개는 뺌. 이미지당 잎 상자 {leaf['boxes_per_image']['min']}–{leaf['boxes_per_image']['max']}개(중앙값 {leaf['boxes_per_image']['median']}).", "",
          "## 3. v14 안의 중복 사진", "",
          f"- **1쌍, 2장**: `IMG_7118` 과 `f832b638-9a16-481a-a421-9754f95a134c` (dHash 거리 1, 둘 다 우리 사진 ph0169). 두 모델 모두 **같은 겹(1겹)**에 있습니다(옮길 필요 없었음). 연속 촬영(IMG_7251/7252, IMG_7173/7174)은 거리 39–40으로 다른 사진으로 봤습니다(기준 ≤ 20).", "",
          "## 4. 267장 적용", ""]
    for key, (name, cls, folder) in MODELS.items():
        a = applied(name)
        L.append(f"- `{name}`: " + (f"상자 {a['boxes']}개, 사진당 중앙값 {a['median']}(최대 {a['max']}), 상자가 없는 사진 {a['none']}장. 밀착 인화 `contact_sheets_267/{'canopy' if key == 'canopy' else 'leafbox'}/` (20장씩 14장)" if a else "아직 없음"))
    L += [f"- 267장 중 {seen}장은 v14 학습 이미지와 같은 사진입니다(`seen`, 분홍 글씨). 이 사진에서는 상자가 실제보다 좋아 보입니다. 나머지 {267 - seen}장이 처음 보는 사진입니다.",
          "- 신뢰도 기준 canopy 0.25(NMS IoU 0.5, 최대 50개), 잎 0.25(NMS IoU 0.7, 최대 300개). Ultralytics 기본값 바탕이고 조정하지 않았습니다.", "",
          "## 5. 멈춘 것 (지우지 않고 paused 표시)", "",
          "- 자동 그룹(색 군집), 그룹별 분할 모델 2개, SAM 자동 라벨 분할 모델(통합 포함). `PAUSED.md` 참고. 학습은 하나도 돌리지 않았습니다.",
          "- 이미 있는 것: canopy 상자 v2, SAM 마스크 79,021개, 필터 결과(초안 라벨 2,041 / 대기 12,821), 미리 채운 검토 페이지, 계약서. Kaggle에는 분할용 데이터셋 2개(variegated, non_variegated)가 비공개로 올라가 있습니다.",
          "- 그 전에 본 것: 자동 색 군집 그룹은 무늬를 따르지 않았습니다(`MORNING_REPORT.md`).", "",
          "## 6. 한계", "",
          "- 한 기기(iPhone)·한 장소, 사진 단위 무작위 분할(같은 포기의 비슷한 사진이 양쪽에 있을 수 있어 점수가 낙관적일 수 있음).",
          "- 픽셀 단위만 있습니다(스케일 없음). 색은 보정하지 않은 값입니다.",
          "- 상자 검출이라 잎 모양(마스크)은 없습니다.", ""]
    hits = checks.scan_tokens(rdir)
    L += [f"점검: 실행 폴더의 토큰 문자열 {len(hits)}건, Roboflow 호출 코드 {len(checks.roboflow_calls(common.REPO_ROOT / 'phone_analysis' / 'foliage_draft'))}건, "
          f"human/ 폴더 변경 {'없음' if kernels.load_json(rdir / 'human_snapshot_start.json') == {k: list(v) for k, v in checks.human_snapshot().items()} else '있음!'}.", "", "Commit?"]
    run.write_new(rdir / "BOX_MODELS_REPORT.md", "\n".join(L) + "\n", text=True)
    print(json.dumps({k: fold_scores(rdir, f, c).get("last.pt", {}).get("ap50_mean") for k, (n, c, f) in MODELS.items()}))


if __name__ == "__main__":
    main()
