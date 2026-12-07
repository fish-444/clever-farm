"""Section 7: the morning report (Korean) from the run's JSON files. Writes runs/<run_id>/MORNING_REPORT_FINAL.md.

Use: python -m phone_analysis.foliage_draft.morning
"""

import json

from phone_analysis import common
from phone_analysis.foliage_draft import build, checks, kernels, run


def _j(path):
    return kernels.load_json(path) if path.is_file() else None


def _fmt(stat):
    if not stat:
        return "—"
    return f"{stat['mean']:.3f} ({stat['min']:.3f}–{stat['max']:.3f})"


def main():
    cfg = run.load()
    rdir, ldir = run.run_dir(cfg), run.leaf_dir(cfg)
    lines = ["# 아침 보고 — 알로카시아 잎 분할 첫 실행 (자동 초안 `auto_draft`, 점수는 `vs_auto_labels`)", ""]
    log = (rdir / "OVERNIGHT_LOG.md").read_text(encoding="utf-8")
    lines += ["## 1. 무엇이 돌았나", "", "시각별 기록 전체는 `OVERNIGHT_LOG.md`. 커널:", ""]
    for name in ("zero_shot", "canopy_cv", "canopy_final", "sam") + tuple(f"train_{m}" for m in build.MODEL_ORDER):
        info = _j(rdir / "outputs" / name / "run_info.json")
        lines.append(f"- `{name}`: {'완료' if info else '결과 없음'}")
    lines += ["", "## 2. 개수", ""]
    match = _j(rdir / "canopy_v14_match.json")
    cv = _j(rdir / "outputs" / "canopy_cv" / "summary.json")
    boxes = _j(run.canopy_boxes_path(cfg))
    if match:
        seen = sum(1 for m in match["matches"] if m["file_id"])
        lines.append(f"- v14 내보내기: 이미지 {match['counts']['images']} ({match['counts']['splits']}), canopy {match['counts']['canopy']} "
                     f"(**프로젝트 집계 751 vs 내보내기 753**; 크기 0에 가까운 1개 버림). 우리 사진과 짝: {seen}장 (`seen_by_canopy_model`).")
    if cv:
        lines.append(f"- canopy 검출기 겹별 mAP50 (사람 라벨이라 canopy 모델에는 실제 점수, 한 기기·한 장소): last.pt {_fmt(cv.get('last.pt'))}, best.pt {_fmt(cv.get('best.pt'))}")
    if boxes:
        s = boxes["summary"]
        lines.append(f"- canopy 상자: {s['canopies']}개 — 출처별 {s['by_source']}; 1단계 출처(사진 수) {s['step1_source']}; zero-shot 대체 사용 {s['fallback_used']}장; "
                     f"located 불일치로 둘 다 남긴 사진 {len(s['review_located_mismatch'])}장; canopy 없는 사진 {len(s['photos_without_canopy'])}장")
    groups = _j(rdir / "group_summary.json")
    if groups:
        lines.append(f"- 그룹: 무늬종 {groups['variegated']}, 비무늬종 {groups['non_variegated']}, unknown {groups['unknown']} ({groups['unknown_reasons']})")
    dist = _j(rdir / "filter_distributions.json")
    filt = _j(rdir / "filter_summary.json")
    if dist and filt:
        lines.append(f"- 잎 제안(SAM 마스크): {dist['masks']}개 (상자 밖 중심 {dist['dropped_centre_outside_box']}개 제외) → 초안 라벨 {filt['keep']}개, 검토 대기 {filt['queue_masks']}개, 크기로 제외 {filt['reject_area']}개. "
                     f"canopy {filt['canopies']}개 중 학습 {filt['canopies_train']}개, 빠짐 {filt['canopies_dropped']}")
    summary = _j(rdir / "dataset_summary.json")
    if summary:
        for m, s in summary.items():
            lines.append(f"- `{m}`: 사진 {s['photos']}장, 잎 라벨 {s['leaf_labels']}, canopy 라벨 {s['canopy_labels']}, 가림 처리한 사진 {s['photos_with_blackout']}")
    lines += ["", "## 3. 밀착 인화", "", "`contact_sheets/` — 그룹마다 canopy 상자(그룹 색), 남긴 잎 마스크, 대기 마스크(빨간 선); `canopy_sources.jpg` 는 상자 출처별 색.", ""]
    ev = _j(rdir / "evaluation_vs_auto_labels.json")
    lines += ["## 4. 비교 표 (`auto_draft`, `vs_auto_labels` — 자동 라벨과의 일치도이지 정확도가 아닙니다)", ""]
    if ev:
        lines.append("| 모델 | 평가 사진 | leaf mask AP50 평균 (최소–최대) | leaf mask AP50-95 | 대기 마스크를 찾은 비율(힌트) |")
        lines.append("|---|---|---|---|---|")
        for m in build.MODEL_ORDER:
            e = ev["models"].get(m, {})
            if "best.pt" not in e:
                lines.append(f"| `{m}` | — | 돌지 않음 | — | — |")
                continue
            for scope, leaf in e["best.pt"].items():
                hint = ev["queue_hint"].get(m, {}) if scope == "own_val" else {}
                share = f"{hint.get('found_by_model')}/{hint.get('queued_masks_in_val_photos')}" if hint else ""
                lines.append(f"| `{m}` (best.pt) | {scope} | {_fmt(leaf.get('leaf', {}).get('ap50'))} | {_fmt(leaf.get('leaf', {}).get('ap50_95'))} | {share} |")
        lines.append("")
        lines.append("`val_of_foliage_variegated` / `val_of_foliage_non_variegated` = 통합 모델을 각 그룹 모델과 **같은 검증 사진·같은 라벨**에 채점한 값. last.pt 값은 `evaluation_vs_auto_labels.json`.")
    else:
        lines.append("평가 결과 없음.")
    dup = _j(rdir / "near_duplicates.json")
    if dup:
        lines.append("")
        lines.append(f"근접 중복(dHash 거리 ≤ {dup['hash']['max_distance']}): 전체 {dup['pairs_total']}쌍. 겹별 학습↔검증 쌍: "
                     + "; ".join(f"{m} " + ", ".join(str(r["train_val_pairs"]) for r in rows) for m, rows in dup["per_model"].items()))
    lines += ["", "## 5. 먼저 볼 것 (순서대로)", "",
              "1. 그룹 분포 그림 `group_plot.png` (색 군집이 무늬종/비무늬종을 제대로 갈랐는지)",
              "2. `unknown` canopy (`data/labels/foliage_leaf_mask/auto/<run_id>/canopy_groups.json`)",
              "3. 검토 대기 상위 30개 (`review_queue.json` 의 rank 1–30)"]
    if ev and ev["disagreement"]:
        worst = ", ".join(f"{r['file_id']}({r['f1_between_models']})" for r in ev["disagreement"][:8])
        lines.append(f"4. 두 모델이 가장 다르게 본 사진: {worst}")
    lines += ["", "## 6. 검토 페이지", "", "`review/foliage_leaf_mask_prefilled/index.html` (Chrome/Edge). canopy 상자와 잎 마스크가 자동 라벨로 채워져 있고, "
              "canopy id 끝에 자동 그룹(`_auto_variegated` 등)이 붙어 있습니다. 그룹은 비어 있으니 직접 고르세요. 저장 폴더는 `data/labels/foliage_leaf_mask/human/` "
              "(이 실행은 human/ 에 아무것도 쓰지 않았습니다). 기존 알로카시아 페이지 형식이라 canopy 상자와 잎 마스크가 한 페이지에 있습니다.", ""]
    hits = checks.scan_tokens(rdir)
    before = _j(rdir / "human_snapshot_start.json") or {}
    after = {k: list(v) for k, v in checks.human_snapshot().items()}
    lines += ["## 7. 한계", "",
              "- 라벨이 모두 자동입니다(사람이 본 것은 canopy 검출기의 v14 상자뿐).",
              "- 잎 모델 점수는 자동 라벨 대비입니다. 정확도가 아닙니다.",
              "- 픽셀 단위만 있습니다(스케일 없음).",
              "- 색은 보정하지 않은 값입니다.",
              "- 한 기기(iPhone)·한 장소입니다.",
              "- 사진 단위 무작위 분할이라 같은 포기의 비슷한 사진이 양쪽에 있을 수 있어 점수가 낙관적입니다.",
              "", f"점검: 토큰 문자열 {len(hits)}건, human/ 변경 {'없음' if before == after else '있음!'}, Roboflow 호출 코드 {len(checks.roboflow_calls(common.REPO_ROOT / 'phone_analysis' / 'foliage_draft'))}건.",
              "", "Commit?"]
    run.write_new(rdir / "MORNING_REPORT_FINAL.md", "\n".join(lines) + "\n", text=True)
    print("ok")


if __name__ == "__main__":
    main()
