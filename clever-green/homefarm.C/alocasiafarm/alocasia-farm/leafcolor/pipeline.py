"""원본 → 크롭 → 배경 제거 → 마스크 → 마스크 안쪽만 색 측정, 그리고 저장.

## 파일 이름 규칙

박스 하나는 **키 하나**를 갖는다: `사진이름__003_old`.
그 키로 네 개의 산출물과 표 한 줄이 전부 이어진다.

```
crops/   사진이름__003_old.png    여백 조금 준 크롭 (RGB)
cutout/  사진이름__003_old.png    배경을 투명으로 지운 것 (RGBA)
mask/    사진이름__003_old.png    이진 마스크 (L, 0 또는 255)
overlay/ 사진이름__003_old.png    마스크 경계를 그려 놓은 확인용
leafcolor.csv / .json            같은 키를 가진 한 줄
```

원본은 건드리지 않는다. 대신 표의 `image` 칸에 원본 경로가 그대로 들어간다.

## 색은 어디서 재는가

마스크는 작게(384px) 만들고 원래 크기로 늘리지만, **색은 원본 해상도의 픽셀로
잰다.** 줄인 이미지로 색을 재면 잎 가장자리에서 배경과 섞인 픽셀이 생겨
평균이 배경 쪽으로 끌린다. 줄이는 건 '어디가 잎이냐'를 정할 때만 쓴다.

여기에 더해 마스크를 한 번 **깎아서(erode)** 쓴다. 잎 경계 한두 픽셀은 렌즈
때문에 잎과 배경이 섞인 값이라, 남겨 두면 배경색이 조금씩 새어 든다.
`--edge-erode 0` 으로 끌 수 있다.
"""

from __future__ import annotations

import csv
import json
import os
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from . import boxes as boxes_mod
from . import color as color_mod
from . import segment as segment_mod

SUBDIRS = ("crops", "cutout", "mask", "overlay")

# CSV 에 넣지 않는 것 — 히스토그램은 따로 hist.csv 로 낸다
_NON_SCALAR = {"hist"}


# --------------------------------------------------------------------------- 산출물
def _boundary(m: np.ndarray) -> np.ndarray:
    return m & ~segment_mod.erode(m, 1)


def save_artifacts(out_dir: str, key: str, crop: np.ndarray,
                   mask: np.ndarray) -> Dict[str, str]:
    """크롭·컷아웃·마스크·오버레이를 같은 이름으로 저장한다."""
    paths = {}
    for sub in SUBDIRS:
        os.makedirs(os.path.join(out_dir, sub), exist_ok=True)

    p = os.path.join(out_dir, "crops", f"{key}.png")
    Image.fromarray(crop.astype(np.uint8), "RGB").save(p)
    paths["crop"] = p

    # 컷아웃은 알파로 지운다. 배경을 검게 칠하면 나중에 누군가 그 검정을 잎으로
    # 세는 사고가 난다 — 알파 0 이면 적어도 '비어 있다'가 파일에 남는다.
    rgba = np.dstack([crop.astype(np.uint8),
                      (mask.astype(np.uint8) * 255)])
    p = os.path.join(out_dir, "cutout", f"{key}.png")
    Image.fromarray(rgba, "RGBA").save(p)
    paths["cutout"] = p

    p = os.path.join(out_dir, "mask", f"{key}.png")
    Image.fromarray((mask.astype(np.uint8) * 255), "L").save(p)
    paths["mask"] = p

    ov = crop.astype(np.uint8).copy()
    edge = _boundary(mask)
    ov[edge] = [255, 0, 255]
    p = os.path.join(out_dir, "overlay", f"{key}.png")
    Image.fromarray(ov, "RGB").save(p)
    paths["overlay"] = p
    return paths


# --------------------------------------------------------------------------- 한 장
def analyze_image(image_path: str, box_list: List[dict], out_dir: str, *,
                  backend: str = "auto", pad: float = 0.08,
                  edge_erode: int = 1, bins: int = color_mod.HIST_BINS,
                  drop_specular: bool = True, min_pixels: int = 50,
                  white_ref: Optional[Sequence[float]] = None,
                  save: bool = True,
                  min_conf: float = 0.0,
                  classes: Optional[Sequence[str]] = None,
                  drop_canopy: bool = False) -> List[Dict]:
    """사진 한 장 + 그 사진의 박스들 → 박스마다 기록 하나."""
    img = Image.open(image_path).convert("RGB")
    arr = np.array(img)
    H, W = arr.shape[:2]
    stem = os.path.splitext(os.path.basename(image_path))[0]

    prepared = boxes_mod.prepare(box_list, W, H, pad=pad, classes=classes,
                                 min_conf=min_conf, drop_canopy=drop_canopy)

    records: List[Dict] = []
    for b in prepared:
        crop = arr[b["cy1"]:b["cy2"], b["cx1"]:b["cx2"]]
        mask, used = segment_mod.segment(crop, backend=backend)

        # 경계 픽셀은 잎과 배경이 섞여 있다. 색 측정에서만 뺀다 —
        # 저장하는 마스크는 깎기 전 것이라 눈으로 봤을 때 잎 모양 그대로다.
        m_for_color = segment_mod.erode(mask, edge_erode) if edge_erode else mask
        if not m_for_color.any():
            m_for_color = mask

        stats = color_mod.analyze(crop, m_for_color, bins=bins,
                                  drop_specular=drop_specular,
                                  white_ref=np.array(white_ref) if white_ref else None)

        key = boxes_mod.box_key(stem, b["index"], b)
        rec: Dict = {
            "key": key,
            "image": image_path,
            "image_w": W, "image_h": H,
            "index": b["index"], "src_index": b["src_index"],
            "cls": b["cls"], "stage": b["stage"], "conf": round(b.get("conf", 0.0), 4),
            "x1": round(b["x1"], 1), "y1": round(b["y1"], 1),
            "x2": round(b["x2"], 1), "y2": round(b["y2"], 1),
            "crop_x1": b["cx1"], "crop_y1": b["cy1"],
            "crop_x2": b["cx2"], "crop_y2": b["cy2"],
            "crop_w": b["crop_w"], "crop_h": b["crop_h"],
            "backend": used,
            "edge_erode": edge_erode,
        }
        rec.update(stats)
        # 픽셀이 너무 적으면 통계가 흔들린다. 버리지 않고 표시만 한다 —
        # 버리면 왜 없어졌는지 나중에 알 길이 없다.
        rec["ok"] = bool(stats["n_pixels"] >= min_pixels)
        if not rec["ok"]:
            rec["note"] = f"유효 픽셀 {stats['n_pixels']}개 (< {min_pixels})"

        if save:
            paths = save_artifacts(out_dir, key, crop, mask)
            rec.update({f"path_{k}": v for k, v in paths.items()})
        records.append(rec)
    return records


# --------------------------------------------------------------------------- 여러 장
def find_boxes_file(image_path: str, box_dir: Optional[str]) -> Optional[str]:
    """사진 옆이나 지정 폴더에서 같은 이름의 박스 파일을 찾는다."""
    stem = os.path.splitext(os.path.basename(image_path))[0]
    roots = [box_dir] if box_dir else [os.path.dirname(image_path) or "."]
    for root in roots:
        for ext in (".json", ".txt"):
            p = os.path.join(root, stem + ext)
            if os.path.exists(p):
                return p
    return None


def run(image_paths: Sequence[str], out_dir: str, *,
        box_dir: Optional[str] = None,
        names: Optional[Sequence[str]] = None,
        **kw) -> List[Dict]:
    """여러 장을 돌린다. 박스 파일이 없는 사진은 건너뛰고 그 사실을 알린다."""
    os.makedirs(out_dir, exist_ok=True)
    all_recs: List[Dict] = []
    for p in image_paths:
        bp = find_boxes_file(p, box_dir)
        if bp is None:
            print(f"  [건너뜀] {p} — 박스 파일이 없습니다 "
                  f"({os.path.splitext(os.path.basename(p))[0]}.json 또는 .txt)")
            continue
        with Image.open(p) as im:
            W, H = im.size
        bl = boxes_mod.load_boxes(bp, width=W, height=H, names=names)
        recs = analyze_image(p, bl, out_dir, **kw)
        n_ok = sum(1 for r in recs if r["ok"])
        print(f"  {os.path.basename(p)}: 박스 {len(bl)}개 → 측정 {len(recs)}개"
              f"{'' if n_ok == len(recs) else f' (쓸 만한 것 {n_ok}개)'}")
        all_recs.extend(recs)
    return all_recs


# --------------------------------------------------------------------------- 쓰기
def write_json(records: List[Dict], path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)


def write_csv(records: List[Dict], path: str) -> None:
    """스칼라 값만. 히스토그램은 hist.csv 로 따로 나간다."""
    if not records:
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            f.write("")
        return
    cols: List[str] = []
    for r in records:
        for k in r:
            if k not in _NON_SCALAR and k not in cols:
                cols.append(k)
    # utf-8-sig — 엑셀이 BOM 없는 UTF-8 CSV 의 한글을 깨뜨린다
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in records:
            w.writerow({k: r.get(k, "") for k in cols})


def write_hist_csv(records: List[Dict], path: str) -> None:
    """히스토그램을 넓은 표로. 한 줄이 키 하나, 칸은 r_00..b_NN."""
    recs = [r for r in records if isinstance(r.get("hist"), dict)]
    if not recs:
        return
    bins = len(recs[0]["hist"]["r"])
    cols = ["key", "stage"] + [f"{c}_{i:02d}" for c in "rgb" for i in range(bins)]
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in recs:
            row = [r["key"], r.get("stage", "")]
            for c in "rgb":
                row.extend(r["hist"][c])
            w.writerow(row)


# --------------------------------------------------------------------------- 분리도
# 색 특징을 잔뜩 뽑아 놓고 "그래서 어느 값이 신엽/성엽/노엽을 가르냐"를 모르면
# 학습을 시작할 수가 없다. 그래서 단계별 평균과 함께 분리도를 같이 낸다.
def separability(records: List[Dict], features: Optional[Sequence[str]] = None,
                 min_per_stage: int = 3) -> List[Dict]:
    """특징마다 단계 간 분리도(eta^2)를 재서 큰 순으로 돌려준다.

    eta^2 = 단계 간 분산 / 전체 분산. 0 이면 단계별 평균이 다 같아서 못 가르고,
    1 에 가까우면 단계별로 값이 뚜렷이 갈린다는 뜻이다. 학습 특징을 고를 때
    위에서부터 보면 된다.

    주의: 이건 **한 특징만 볼 때**의 분리도다. eta^2 가 낮아도 다른 특징과
    함께 쓰면 도움이 될 수 있고, 높다고 인과가 있는 것도 아니다. 여기 자료가
    한 사진에서만 나왔다면 '단계'가 아니라 '위치·조명'을 재고 있을 수도 있다.
    """
    ok = [r for r in records if r.get("ok")]
    stages = sorted({r.get("stage", "?") for r in ok})
    if len(stages) < 2:
        return []
    groups = {s: [r for r in ok if r.get("stage") == s] for s in stages}
    groups = {s: g for s, g in groups.items() if len(g) >= min_per_stage}
    if len(groups) < 2:
        return []

    if features is None:
        skip = {"index", "src_index", "conf", "image_w", "image_h",
                "x1", "y1", "x2", "y2", "crop_x1", "crop_y1", "crop_x2",
                "crop_y2", "crop_w", "crop_h", "n_pixels", "n_mask_pixels",
                "n_box_pixels", "specular_dropped", "edge_erode"}
        features = [k for k, v in ok[0].items()
                    if isinstance(v, (int, float)) and not isinstance(v, bool)
                    and k not in skip]

    out = []
    for feat in features:
        vals = {s: np.array([r[feat] for r in g if isinstance(r.get(feat), (int, float))
                             and np.isfinite(r.get(feat))], dtype=float)
                for s, g in groups.items()}
        vals = {s: v for s, v in vals.items() if v.size >= min_per_stage}
        if len(vals) < 2:
            continue
        allv = np.concatenate(list(vals.values()))
        gm = allv.mean()
        ss_tot = float(((allv - gm) ** 2).sum())
        if ss_tot <= 1e-12:
            continue
        ss_b = float(sum(v.size * (v.mean() - gm) ** 2 for v in vals.values()))
        row = {"feature": feat, "eta2": ss_b / ss_tot, "n": int(allv.size)}
        for s, v in vals.items():
            row[f"mean_{s}"] = float(v.mean())
        out.append(row)
    out.sort(key=lambda r: -r["eta2"])
    return out


def write_separability(rows: List[Dict], path: str) -> None:
    if not rows:
        return
    cols: List[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


# --------------------------------------------------------------------------- 보고
def report(records: List[Dict], sep_rows: Optional[List[Dict]] = None,
           top: int = 12) -> str:
    """사람이 읽을 요약. 단계별 개수·대표값, 그리고 잘 가르는 특징 순위."""
    if not records:
        return "측정된 박스가 없습니다."
    lines: List[str] = []
    ok = [r for r in records if r.get("ok")]
    lines.append(f"[측정] 박스 {len(records)}개 중 쓸 만한 것 {len(ok)}개")

    backends: Dict[str, int] = {}
    for r in records:
        backends[r.get("backend", "?")] = backends.get(r.get("backend", "?"), 0) + 1
    lines.append("  배경 제거: " + ", ".join(f"{k} {v}개" for k, v in sorted(backends.items())))
    if any("box" in k for k in backends):
        lines.append("  ⚠ box 로 떨어진 건 마스크를 못 만든 것입니다 — 그 줄은 배경이 섞여 있습니다.")

    cov = [r["mask_coverage"] for r in ok if np.isfinite(r.get("mask_coverage", np.nan))]
    if cov:
        lines.append(f"  마스크가 박스에서 차지한 비율: 평균 {np.mean(cov):.0%} "
                     f"(최소 {min(cov):.0%}, 최대 {max(cov):.0%})")

    stages = sorted({r.get("stage", "?") for r in ok})
    if stages:
        def mean_of(group, k):
            v = [r[k] for r in group
                 if isinstance(r.get(k), (int, float)) and np.isfinite(r[k])]
            return float(np.mean(v)) if v else float("nan")

        def fmt(x, w=6, d=1):
            return f"{x:{w}.{d}f}" if np.isfinite(x) else "—".rjust(w)

        lines.append("")
        lines.append("[단계별 RGB]  개수      R      G      B     ExG   ExG_norm")
        for s_ in stages:
            g = [r for r in ok if r.get("stage") == s_]
            if not g:
                continue
            lines.append(f"  {s_:<8} {len(g):>5}  {fmt(mean_of(g,'r_mean'))} "
                         f"{fmt(mean_of(g,'g_mean'))} {fmt(mean_of(g,'b_mean'))} "
                         f"{fmt(mean_of(g,'exg_mean'))}  {fmt(mean_of(g,'exg_norm_mean'),8,3)}")

        lines.append("")
        lines.append("[단계별 Lab/HSV]     L*    a*(초록↔빨강)  b*(파랑↔노랑)   채도    Hue(도)")
        for s_ in stages:
            g = [r for r in ok if r.get("stage") == s_]
            if not g:
                continue
            lines.append(f"  {s_:<8} {fmt(mean_of(g,'lab_L_mean'))}  "
                         f"{fmt(mean_of(g,'lab_a_mean'),12)}  "
                         f"{fmt(mean_of(g,'lab_b_mean'),12)}  "
                         f"{fmt(mean_of(g,'lab_cab_mean'))}  "
                         f"{fmt(mean_of(g,'hsv_h_circmean'),8)}")
        lines.append("  b* 가 클수록 노랗다 — 노엽이 성엽보다 확실히 높아야 정상이다.")

    if sep_rows:
        lines.append("")
        lines.append(f"[단계를 잘 가르는 특징]  eta^2 = 단계 간 분산 / 전체 분산 (1 에 가까울수록 잘 갈림)")
        for r in sep_rows[:top]:
            means = "  ".join(f"{k[5:]}={v:.3g}" for k, v in r.items() if k.startswith("mean_"))
            lines.append(f"  {r['eta2']:.3f}  {r['feature']:<20} {means}")
        lines.append("  (한 특징만 볼 때의 값입니다. 자료가 한 사진에서만 나왔다면")
        lines.append("   단계가 아니라 조명·위치를 재고 있을 수 있습니다.)")
    return "\n".join(lines)
