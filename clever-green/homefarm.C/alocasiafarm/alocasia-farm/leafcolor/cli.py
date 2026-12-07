"""잎 색 측정 파이프라인 — 명령줄.

    python main.py 사진.jpg                          # 옆에 사진.json 이 있어야 한다
    python main.py 사진들/*.jpg --boxes-dir 라벨/     # 박스를 다른 폴더에서 찾는다
    python main.py 사진.jpg --backend kmeans --out 결과
    python main.py 사진.jpg --classes shoot,mature,old --no-canopy
    python main.py 사진.jpg --compare-backends        # 배경 제거 방법을 바꿔 가며 비교

박스 파일은 사진과 **같은 이름**이어야 한다(`a.jpg` → `a.json` 또는 `a.txt`).
YOLO txt 를 쓸 때는 클래스 이름을 `--names shoot,mature,old` 로 알려 준다.
"""

from __future__ import annotations

import argparse
import glob
import os
import sys
from typing import List

import numpy as np

from PIL import Image

from . import boxes as boxes_mod
from . import color as color_mod
from . import pipeline
from . import plants as plants_mod
from . import segment as segment_mod


def expand(patterns: List[str]) -> List[str]:
    """와일드카드를 편다. 윈도우 cmd 는 셸이 안 펴 주기 때문에 여기서 한다."""
    out: List[str] = []
    for p in patterns:
        hits = sorted(glob.glob(p))
        out.extend(hits if hits else ([p] if os.path.exists(p) else []))
    seen, uniq = set(), []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq


def compare_backends(image_path: str, box_dir, names, out_dir: str,
                     backends=("kmeans", "exg", "box"), **kw) -> None:
    """같은 박스를 여러 배경제거로 돌려 측정값이 얼마나 달라지는지 본다.

    이걸 붙여 둔 이유가 있다. 초록 문턱(exg)으로 자르면 **부분 갈변한 잎에서
    갈변한 쪽이 잘려 나가**, 남은 픽셀이 더 노래서 b*(노랑축)를 부풀려 잰다.
    노엽 판별에 쓸 축을 바로 그 방향으로 왜곡하는 것이다. 숫자로 봐야 믿긴다.
    (노랑 자체는 exg 도 안 버린다 — segment.py 맨 위의 측정표 참고.)
    """
    bp = pipeline.find_boxes_file(image_path, box_dir)
    if bp is None:
        print(f"[중단] {image_path} 의 박스 파일이 없습니다.")
        return
    with Image.open(image_path) as im:
        W, H = im.size
    bl = boxes_mod.load_boxes(bp, width=W, height=H, names=names)

    print(f"\n[백엔드 비교] {os.path.basename(image_path)}  박스 {len(bl)}개")
    print(f"{'백엔드':<10} {'마스크비율':>9} {'R':>7} {'G':>7} {'B':>7} "
          f"{'ExG':>8} {'b*(노랑)':>9}")
    base = None
    for be in backends:
        recs = pipeline.analyze_image(image_path, bl, out_dir, backend=be,
                                      save=False, **kw)
        ok = [r for r in recs if r["ok"]]
        if not ok:
            print(f"{be:<10} — 쓸 만한 박스가 없습니다")
            continue

        def m(k):
            v = [r[k] for r in ok if np.isfinite(r.get(k, np.nan))]
            return float(np.mean(v)) if v else float("nan")

        row = (m("mask_coverage"), m("r_mean"), m("g_mean"), m("b_mean"),
               m("exg_mean"), m("lab_b_mean"))
        print(f"{be:<10} {row[0]:>8.0%} {row[1]:>7.1f} {row[2]:>7.1f} "
              f"{row[3]:>7.1f} {row[4]:>8.1f} {row[5]:>9.1f}")
        if base is None:
            base = row
        elif np.isfinite(base[5]) and np.isfinite(row[5]):
            print(f"{'':10} {'':>8} {'':>7} {'':>7} {'':>7} "
                  f"{row[4] - base[4]:>+8.1f} {row[5] - base[5]:>+9.1f}  ← 첫 줄 대비")

    print("\n  b*(노랑축)가 백엔드마다 크게 다르면, 마스크가 색을 고르고 있다는 뜻입니다.")
    print("  exg 는 갈변한 픽셀을 빼므로, 부분 갈변한 노엽에서 b* 를 부풀려 잽니다.")


def _run_objects(images, a, names, classes, kw) -> int:
    """캐노피+잎 단위 분석. 사양서 8·9절의 구조를 만든다."""
    import json as _json

    pos_map = {}
    if a.positions:
        with open(a.positions, encoding="utf-8") as f:
            pos_map = _json.load(f)

    okw = {k: v for k, v in kw.items()
           if k in ("pad", "edge_erode", "bins", "drop_specular", "white_ref")}
    os.makedirs(a.out, exist_ok=True)
    results = []
    for p in images:
        bp = pipeline.find_boxes_file(p, a.boxes_dir)
        if bp is None:
            print(f"  [건너뜀] {p} — 박스 파일이 없습니다")
            continue
        with Image.open(p) as im:
            W, H = im.size
        bl = boxes_mod.load_boxes(bp, width=W, height=H, names=names)
        res = plants_mod.analyze_image(p, bl, out_dir=None if a.no_save else a.out,
                                       backend=a.backend, **okw)
        if pos_map:
            plants_mod.attach_positions(res, pos_map)
        jp = os.path.join(a.out, f"{os.path.splitext(os.path.basename(p))[0]}.json")
        plants_mod.to_json(res, jp)
        results.append(res)
        n_amb = sum(1 for l in res["leaves"] if l.get("association_ambiguous"))
        print(f"  {os.path.basename(p)}: 캐노피 {len(res['canopies'])}개, "
              f"잎 {len(res['leaves'])}장"
              + (f", 배정 애매 {n_amb}장" if n_amb else "")
              + (f", 미배정 {len(res['unassigned_leaf_ids'])}장"
                 if res["unassigned_leaf_ids"] else "")
              + (f", 중복후보 {len(res['duplicates'])}쌍" if res["duplicates"] else ""))

    if not results:
        print("\n[중단] 분석된 사진이 없습니다.")
        return 1

    obj_csv = os.path.join(a.out, "objects.csv")
    dup_csv = os.path.join(a.out, "duplicate_candidates.csv")
    plants_mod.to_csv(results, obj_csv)
    plants_mod.duplicates_csv(results, dup_csv)

    print()
    print(_objects_report(results))
    print("\n저장:")
    print(f"  {obj_csv}")
    if os.path.exists(dup_csv):
        print(f"  {dup_csv}   ← label 칸에 1(중복)/0(다른 객체)을 적어")
        print(f"      similarity.evaluate() 에 넣으면 문턱이 나옵니다")
    for r in results:
        print(f"  {os.path.join(a.out, os.path.splitext(os.path.basename(r['image']))[0] + '.json')}")

    if a.timeseries:
        rows = []
        for r in results:
            rows.extend(plants_mod.timeseries_rows(r))
        n = plants_mod.append_timeseries(a.timeseries, rows)
        if n:
            print(f"  {a.timeseries}  (+{n}줄)")
        else:
            print("  [알림] 자리(position_id)가 붙은 캐노피가 없어 시계열은 안 썼습니다.")
            print("         --positions 로 {\"캐노피id\": \"A5\"} 를 주세요.")
    if not a.no_save:
        print(f"  {a.out}/overlay/  ← 마스크가 맞는지 눈으로 확인하세요")
    return 0


def _objects_report(results) -> str:
    import numpy as _np
    lines = []
    nc = sum(len(r["canopies"]) for r in results)
    nl = sum(len(r["leaves"]) for r in results)
    na = sum(1 for r in results for l in r["leaves"] if l.get("association_ambiguous"))
    nu = sum(len(r["unassigned_leaf_ids"]) for r in results)
    lines.append(f"[개체] 캐노피 {nc}개, 잎 {nl}장 "
                 f"(배정 애매 {na}장, 미배정 {nu}장)")

    per = [c.get("leaf_count", 0) for r in results for c in r["canopies"]]
    if per:
        lines.append(f"  캐노피당 잎: 평균 {_np.mean(per):.1f}장 "
                     f"(최소 {min(per)}, 최대 {max(per)})")

    dups = [d for r in results for d in r["duplicates"]]
    if dups:
        hi = [d for d in dups if d["duplicate_score"] >= 0.62]
        lines.append("")
        lines.append(f"[겹친 쌍] {len(dups)}쌍 검사 — 중복 의심 {len(hi)}쌍")
        lines.append("  겹침  색닮음  모양  총점   판단")
        for d in dups[:8]:
            lines.append(f"  {d['g_overlap']:.2f}  {d['g_appearance']:.2f}  "
                         f"{d['g_shape']:.2f}  {d['duplicate_score']:.2f}   {d['why']}")
        lines.append("  * 지우지 않았습니다. 겹쳐 있는 서로 다른 잎이 정상인 작물이라,")
        lines.append("    문턱은 라벨을 붙여 정한 뒤에 적용하세요.")

    stages = {}
    for r in results:
        for l in r["leaves"]:
            stages[l.get("stage", "?")] = stages.get(l.get("stage", "?"), 0) + 1
    if stages:
        lines.append("")
        lines.append("[잎 단계] " + ", ".join(f"{k} {v}장" for k, v in sorted(stages.items())))
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="BBox → 크롭 → 배경 제거 → 마스크 안쪽 픽셀만 색 측정",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__)
    ap.add_argument("images", nargs="+", help="사진 파일 (와일드카드 가능)")
    ap.add_argument("--boxes-dir", help="박스 파일을 찾을 폴더 (기본: 사진과 같은 폴더)")
    ap.add_argument("--out", default="leafcolor_out", help="결과 폴더 (기본: leafcolor_out)")
    ap.add_argument("--backend", default="auto", choices=list(segment_mod.BACKENDS),
                    help="배경 제거 방법 (기본: auto = rembg→grabcut→kmeans)")
    ap.add_argument("--pad", type=float, default=0.08,
                    help="박스를 넓히는 비율. 배경 씨앗을 확보하려고 준다 (기본 0.08)")
    ap.add_argument("--edge-erode", type=int, default=1,
                    help="색 측정 전 마스크를 깎을 픽셀 수. 경계의 섞인 색을 뺀다 (기본 1)")
    ap.add_argument("--bins", type=int, default=color_mod.HIST_BINS,
                    help=f"히스토그램 칸 수 (기본 {color_mod.HIST_BINS})")
    ap.add_argument("--classes", help="이 클래스/단계만 (쉼표로. 예: shoot,mature,old)")
    ap.add_argument("--names", help="YOLO txt 의 클래스 이름 (쉼표로, 번호 순서대로)")
    ap.add_argument("--min-conf", type=float, default=0.0, help="이 신뢰도 미만 박스는 버린다")
    ap.add_argument("--min-pixels", type=int, default=50,
                    help="유효 픽셀이 이보다 적으면 ok=False 로 표시 (기본 50)")
    ap.add_argument("--no-canopy", action="store_true", help="canopy 박스는 빼고 잎만")
    ap.add_argument("--keep-specular", action="store_true",
                    help="흰 반사·검은 그늘 픽셀도 통계에 넣는다 (기본은 뺀다)")
    ap.add_argument("--white-ref", help="화이트밸런스 기준 RGB (예: 210,205,198)")
    ap.add_argument("--no-save", action="store_true", help="이미지 산출물을 안 만든다 (표만)")
    ap.add_argument("--compare-backends", action="store_true",
                    help="배경 제거 방법을 바꿔 가며 측정값 차이를 본다 (첫 사진만)")
    ap.add_argument("--mode", default="objects", choices=("objects", "leaves"),
                    help="objects: 캐노피+잎+배정+중복후보(기본) / leaves: 박스별 색 표만")
    ap.add_argument("--timeseries", help="시계열 CSV 경로. 자리가 붙은 캐노피를 덧붙인다")
    ap.add_argument("--positions", help="캐노피 자리 지정 JSON ({\"canopy_id\": \"A5\"})")
    a = ap.parse_args(argv)

    images = expand(a.images)
    if not images:
        print("[중단] 사진을 못 찾았습니다.")
        return 1

    white_ref = None
    if a.white_ref:
        try:
            white_ref = [float(x) for x in a.white_ref.split(",")]
            if len(white_ref) != 3:
                raise ValueError
        except ValueError:
            print("[중단] --white-ref 는 R,G,B 세 숫자여야 합니다 (예: 210,205,198)")
            return 1

    names = [s.strip() for s in a.names.split(",")] if a.names else None
    classes = [s.strip() for s in a.classes.split(",")] if a.classes else None

    kw = dict(pad=a.pad, edge_erode=a.edge_erode, bins=a.bins,
              drop_specular=not a.keep_specular, min_pixels=a.min_pixels,
              white_ref=white_ref, classes=classes, min_conf=a.min_conf,
              drop_canopy=a.no_canopy)

    if a.compare_backends:
        compare_backends(images[0], a.boxes_dir, names, a.out, **kw)
        return 0

    print(f"\n[시작] 사진 {len(images)}장, 배경 제거 '{a.backend}', 모드 {a.mode}")
    if a.mode == "objects":
        return _run_objects(images, a, names, classes, kw)

    recs = pipeline.run(images, a.out, box_dir=a.boxes_dir, names=names,
                        backend=a.backend, save=not a.no_save, **kw)
    if not recs:
        print("\n[중단] 측정된 박스가 없습니다.")
        return 1

    os.makedirs(a.out, exist_ok=True)
    csv_p = os.path.join(a.out, "leafcolor.csv")
    json_p = os.path.join(a.out, "leafcolor.json")
    hist_p = os.path.join(a.out, "hist.csv")
    sep_p = os.path.join(a.out, "separability.csv")

    pipeline.write_csv(recs, csv_p)
    pipeline.write_json(recs, json_p)
    pipeline.write_hist_csv(recs, hist_p)
    sep = pipeline.separability(recs)
    pipeline.write_separability(sep, sep_p)

    print()
    print(pipeline.report(recs, sep))
    print("\n저장:")
    for p in (csv_p, json_p, hist_p, sep_p if sep else None):
        if p:
            print(f"  {p}")
    if not a.no_save:
        for sub in pipeline.SUBDIRS:
            print(f"  {os.path.join(a.out, sub)}/")
        print("\n  overlay/ 를 몇 장 열어 보세요 — 마스크가 잎을 제대로 땄는지는")
        print("  숫자가 아니라 눈으로 확인해야 합니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
