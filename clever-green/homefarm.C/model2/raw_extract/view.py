"""Owner view of one run: RUN_DIR/view.html — dot charts of the per-leaf raw values, petiole pictures, per-photo tables.

python -I view.py RUN_DIR "A=IMG_1001,IMG_1002" "B=..."
Reads records only. Charts carry no threshold, band or verdict: the owner judges. Petiole pictures come from petiole_view.py.
"""
import html
import json
import sys
from pathlib import Path


def mid(col, key, sub=None):
    """Median (p50) of a percentile list of a colour block, or None."""
    v = col.get(key)
    if v is None:
        return None
    v = v[sub] if sub else v
    return v[col["percentile_levels"].index(50)]


def leaf_values(l, photo_px):
    m, c, o = l.get("morphology", {}), l.get("colour_absolute", {}), l.get("colour_own_reference", {})
    t, e = l.get("colour_regional", {}).get("tip_to_base", {}), l.get("excluded_pixel_frac", {})
    de = o.get("de2000_percentiles")
    lv = o.get("percentile_levels", [])
    tb = t.get("b_mean") or [None]
    rgb = [mid(c, "rgb_photometric_corrected_percentiles", k) for k in "RGB"] if "rgb_photometric_corrected_percentiles" in c else [None] * 3
    raw = [mid(c, "rgb_original_percentiles", k) for k in "RGB"] if "rgb_original_percentiles" in c else [None] * 3
    return {"R": rgb[0], "G": rgb[1], "B": rgb[2], "R0": raw[0], "G0": raw[1], "B0": raw[2],
            "hex": "#%02X%02X%02X" % tuple(round(v) for v in rgb) if rgb[0] is not None else None,
            "L": mid(c, "lab_photometric_corrected_percentiles", "L"), "a": mid(c, "lab_photometric_corrected_percentiles", "a"),
            "b": mid(c, "lab_photometric_corrected_percentiles", "b"), "chroma": mid(c, "chroma_percentiles"),
            "hue": c.get("hue_circular_mean_deg"),
            "de50": de[lv.index(50)] if de else None, "de95": de[lv.index(95)] if de else None,
            "b_tip": tb[0], "b_base": tb[-1],
            "sheen": e.get("pattern_or_sheen"), "shade": e.get("shade_or_dark"),
            "area": 100 * m["area_px"] / photo_px if "area_px" in m else None, "aspect": m.get("aspect_ratio"),
            "solidity": m.get("solidity"), "circularity": m.get("circularity"),
            "major": m.get("major_axis_px"), "minor": m.get("minor_axis_px"), "area_px": m.get("area_px"),
            "rgb": rgb if rgb[0] is not None else None, "dist": dist(c, de)}


def dist(c, de):
    """Whole-leaf pixel percentiles (P9) per charted key, so the chart can show the full spread, not only p50."""
    out = {"de": de, "chroma": c.get("chroma_percentiles"), "hue": c.get("hue_percentiles_deg_unwrapped")}
    for blk, keys in (("rgb_photometric_corrected_percentiles", "RGB"), ("lab_photometric_corrected_percentiles", "Lab")):
        out.update({k: c[blk][k] for k in keys if blk in c})
    return {k: v for k, v in out.items() if v}


CHARTS = [("R", "R (sRGB 0–255, 잎 전체 픽셀, 밝기 보정 후)"), ("G", "G (sRGB 0–255, 잎 전체 픽셀, 밝기 보정 후)"), ("B", "B (sRGB 0–255, 잎 전체 픽셀, 밝기 보정 후)"),
          ("L", "밝기 L (잎 전체 픽셀)"), ("a", "a (− 초록 ↔ + 빨강, 잎 전체 픽셀)"), ("b", "b (− 파랑 ↔ + 노랑, 잎 전체 픽셀)"),
          ("chroma", "채도 (잎 전체 픽셀)"), ("hue", "색상각 ° (잎 전체 픽셀, 원형 평균 근처로 펼침)"),
          ("de", "잎 안 색 차이 ΔE2000 (잎 전체 픽셀, 잎 자신의 기준색 대비)"),
          ("b_tip", "잎끝 쪽 칸(1/10)의 b 평균"), ("b_base", "잎밑 쪽 칸(10/10)의 b 평균"),
          ("sheen", "무늬·반사로 제외된 비율"), ("shade", "그늘·어두움으로 제외된 비율"),
          ("area", "잎 면적 (사진 대비 %)"), ("aspect", "길이/폭"), ("solidity", "볼록도"), ("circularity", "원형도")]
TABLE = [("R", "R", 0), ("G", "G", 0), ("B", "B", 0), ("R0", "원본 R", 0), ("G0", "원본 G", 0), ("B0", "원본 B", 0), ("area_px", "면적 px", 0), ("area", "사진 대비 %", 2), ("major", "긴 축", 0), ("minor", "짧은 축", 0), ("aspect", "길이/폭", 2),
         ("solidity", "볼록도", 2), ("circularity", "원형도", 2), ("L", "L", 1), ("a", "a", 1), ("b", "b", 1), ("chroma", "채도", 1),
         ("hue", "색상각°", 0), ("de50", "ΔE 중앙", 1), ("de95", "ΔE p95", 1), ("sheen", "무늬·반사 제외", 2), ("shade", "그늘·어두움 제외", 2)]


def fmt(v, nd):
    return "–" if v is None else f"{v:,.{nd}f}"


def fill(rgb):
    return "rgb(%d,%d,%d)" % tuple(rgb) if rgb else "none"


def chart(key, title, photos):
    """One chart: x = photo (plant groups set apart), one mark per leaf coloured by that leaf's median colour.
    Keys with pixel percentiles get a box (p25–p75), whisker (p1–p99) and dot (p50); scalar keys get a dot."""
    W, H, left, top, bottom = 1000, 190, 52, 26, 40
    get = lambda l: l["dist"].get(key) or ([l[key]] * 9 if l.get(key) is not None else None)
    vals = [v for p in photos for l in p["leaves"] if get(l) for v in get(l)]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    y = lambda v: top + (H - top - bottom) * (hi - v) / (hi - lo)
    n_gap = len({p["group"] for p in photos}) - 1
    step = (W - left - 10) / (len(photos) + 0.6 * n_gap)
    s = [f"<figure><figcaption>{html.escape(title)}</figcaption><svg viewBox='0 0 {W} {H}' role='img' aria-label='{html.escape(title)}'>"]
    for i in range(4):
        v = lo + (hi - lo) * i / 3
        s.append(f"<line x1='{left}' x2='{W - 10}' y1='{y(v):.1f}' y2='{y(v):.1f}' class='g'/><text x='{left - 6}' y='{y(v) + 4:.1f}' text-anchor='end'>{v:.2f}</text>")
    x, prev, start = left - step / 2, None, {}
    for p in photos:
        x += step * (1.6 if prev not in (None, p["group"]) else 1)
        prev = p["group"]
        start.setdefault(p["group"], []).append(x)
        s.append(f"<text x='{x:.1f}' y='{H - 24}' text-anchor='middle'>{p['name'][-4:]}</text>")
        sp = min(9, step * 0.85 / max(len(p["leaves"]), 1))   # spread a photo's leaves so they stay apart
        for j, l in enumerate(p["leaves"]):
            q = get(l)
            if q is None:
                continue
            cx, w = x + (j - (len(p["leaves"]) - 1) / 2) * sp, sp * 0.35
            tip = f"<title>{p['name']} {l['id']}: " + (" / ".join(f"p{lv} {v:.2f}" for lv, v in zip((1, 5, 10, 25, 50, 75, 90, 95, 99), q))
                                                        if key in l["dist"] else f"{q[4]:.2f}") + "</title>"
            if key in l["dist"]:
                s.append(f"<g><line x1='{cx:.1f}' x2='{cx:.1f}' y1='{y(q[0]):.1f}' y2='{y(q[8]):.1f}' class='w'/>"
                         f"<rect x='{cx - w:.1f}' y='{y(q[5]):.1f}' width='{2 * w:.1f}' height='{max(y(q[3]) - y(q[5]), 1):.1f}' fill='{fill(l['rgb'])}' class='d'/>"
                         f"<circle cx='{cx:.1f}' cy='{y(q[4]):.1f}' r='2.5' class='m'/>{tip}</g>")
            else:
                s.append(f"<circle cx='{cx:.1f}' cy='{y(q[4]):.1f}' r='6' fill='{fill(l['rgb'])}' class='d'>{tip}</circle>")
    for g, xs in start.items():
        s.append(f"<line x1='{xs[0] - step * .4:.1f}' x2='{xs[-1] + step * .4:.1f}' y1='{H - 16}' y2='{H - 16}' class='b'/>"
                 f"<text x='{(xs[0] + xs[-1]) / 2:.1f}' y='{H - 3}' text-anchor='middle' class='gl'>식물 {g}</text>")
    return "".join(s) + "</svg></figure>"


def main():
    run = Path(sys.argv[1])
    photos = []
    for spec in sys.argv[2:]:
        group, names = spec.split("=")
        for name in names.split(","):
            r = json.loads((run / "photos" / name / "core" / "raw.json").read_text(encoding="utf-8"))
            px = r["photo"]["width_px"] * r["photo"]["height_px"]
            photos.append({"group": group, "name": name, "record": r,
                           "leaves": [{"id": l["leaf_local_id"], "score": l["box"].get("score"), **leaf_values(l, px)} for l in r["leaves"]]})
    out = ["""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>사진 추출 값</title><style>
body{font:14px/1.5 system-ui,'Malgun Gothic',sans-serif;margin:0;padding:16px;background:#f6f6f3;color:#1c1c1a}
h1{font-size:20px;margin:0 0 4px}h2{font-size:17px;margin:28px 0 8px;border-bottom:2px solid #1c1c1a;padding-bottom:4px}
.note{color:#555;max-width:900px}.photo{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;background:#fff;border:1px solid #ddd;border-radius:8px;padding:12px;margin:12px 0}
.photo>div{grid-column:1/-1}@media(max-width:700px){.photo{grid-template-columns:1fr}}img{width:100%;border-radius:4px;display:block}
h3{margin:0 0 6px;font-size:15px}.facts{display:flex;flex-wrap:wrap;gap:6px 14px;margin-bottom:8px}.facts b{font-weight:600}
.scroll{overflow-x:auto}table{border-collapse:collapse;font-size:13px;white-space:nowrap}th,td{border-bottom:1px solid #e4e4e0;padding:3px 8px;text-align:right;font-variant-numeric:tabular-nums}
th{background:#efefea;font-weight:600}td:first-child,th:first-child{text-align:left}.sw{display:inline-block;width:14px;height:14px;border:1px solid #999;vertical-align:-2px;border-radius:2px}
.legend span{margin-right:12px}figure{margin:10px 0;background:#fff;border:1px solid #ddd;border-radius:8px;padding:8px 10px}figcaption{font-weight:600}
svg{width:100%;height:auto;display:block}svg text{font-size:11px;fill:#555}svg .gl{font-size:12px;fill:#1c1c1a;font-weight:600}
.g{stroke:#e4e4e0}.b{stroke:#1c1c1a;stroke-width:1.5}.d{stroke:#1c1c1a;stroke-width:1}.w{stroke:#1c1c1a;stroke-width:1}.m{fill:#fff;stroke:#1c1c1a;stroke-width:1}.cap{font-size:12px;color:#555;margin:2px 0 0}</style>
<h1>사진에서 추출한 값</h1>
<p class="note">모든 값은 모델 제안이며 정답과 비교한 적이 없습니다. 이 페이지에는 기준선·정상 범위·판정이 없습니다. 판정은 보시는 분이 합니다.
잎 번호(L01…)는 사진 안에서만 쓰는 번호라 같은 식물의 다른 사진과 같은 잎을 뜻하지 않습니다.</p>
<h2>잎별 값 그래프</h2>
<p class="note">색·ΔE 그래프는 잎 하나의 픽셀 전체 분포입니다: 가는 선 = 1–99번째 백분위, 상자 = 25–75번째, 흰 점 = 중앙값. 상자 색은 그 잎의 중앙값 색입니다.
나머지(잎끝·잎밑 b, 제외 비율, 모양)는 잎 하나에 값 하나라 점으로 그렸습니다. 가로는 사진, 같은 식물끼리 묶었습니다. 점에 마우스를 올리면 사진·잎 번호·값이 나옵니다.
세로 눈금은 그래프마다 자료의 최소–최대에 맞춘 것이고 0에서 시작하지 않습니다.</p>"""]
    out += [chart(k, t, photos) for k, t in CHARTS]
    out.append("""<h2>사진별 그림과 표</h2>
<p class="note legend"><b>왼쪽 그림</b> <span>흰 상자 = 캐노피</span><span>하늘색 상자 = 잎 상자</span><span>노란 선 = 잎 마스크</span><span>빨간 점 = 추정 잎끝</span><span>파란 점 = 추정 잎 밑</span><br>
<b>오른쪽 그림(잎자루)</b> <span>자홍색 칠 = G4 선 모델의 잎자루 확률(진할수록 높음)</span><span>초록 선 = K2 점 모델 후보(파란 점 밑동 → 빨간 점 잎 접합, 숫자 = 상자 점수)</span></p>""")
    group = None
    for p in photos:
        if p["group"] != group:
            group = p["group"]
            out.append(f"<h2>식물 {group}</h2>")
        r, name = p["record"], p["name"]
        can, pets = r["plant"]["canopy_box"], r.get("petioles", [])
        scores = [q["box"]["score"] for q in pets]
        facts = [("크기", f"{r['photo']['width_px']}×{r['photo']['height_px']}"), ("잎", len(p["leaves"])),
                 ("캐노피 상자", f"있음 (점수 {can['score']:.2f})" if "xyxy" in can else "없음 → K2 안 돌림"),
                 ("K2 잎자루 후보", f"{len(pets)}개" + (f" (상자 점수 {min(scores):.2f}–{max(scores):.2f})" if pets else ""))]
        rows = "".join(f"<tr><td>{l['id']}</td><td>{fmt(l['score'], 2)}</td><td><span class='sw' style='background:{fill(l['rgb'])}'></span> {l['hex'] or '–'}</td>"
                       + "".join(f"<td>{fmt(l[k], nd)}</td>" for k, _, nd in TABLE) + "</tr>" for l in p["leaves"])
        pic = lambda sub, alt: f"<a href='validation/{sub}/{name}.jpg'><img loading='lazy' src='validation/{sub}/{name}.jpg' alt='{name} {alt}'></a>"
        out.append(f"<div class='photo'>{pic('overlays', '잎 오버레이')}{pic('petioles', '잎자루')}<div><h3>{name}</h3><div class='facts'>"
                   + "".join(f"<span><b>{k}</b> {html.escape(str(v))}</span>" for k, v in facts)
                   + "</div><div class='scroll'><table><tr><th>잎</th><th>상자 점수</th><th>색</th>" + "".join(f"<th>{h}</th>" for _, h, _ in TABLE)
                   + f"</tr>{rows}</table></div></div></div>")
    (run / "view.html").write_text("\n".join(out), encoding="utf-8")
    n = sum(len(p["leaves"]) for p in photos)
    assert "".join(out).count("<tr><td>") == n       # one table row per leaf
    print("ok photos", len(photos), "leaves", n)


if __name__ == "__main__":
    main()
