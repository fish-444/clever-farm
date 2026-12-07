"""Phase S2 (leaf unit) as charts in a Jupyter notebook, for the notebook viewer of VS Code.

  python -m phone_analysis.plant_state_notebook   # -> runs/<run_id>/S2_leaf_charts.ipynb (rebuilt each time; a view, not data)

The cells are run here, in order, and their figures are stored in the notebook, so it shows the charts without a
kernel. Running the cells again in VS Code needs ipykernel. It computes nothing new and writes no verdict.
"""

import base64
import io
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import nbformat

from phone_analysis import common, plant_mask

NAME = "S2_leaf_charts.ipynb"

CELLS = [
("md", """# 식물 상태 S2 — 잎 단위 값 그래프

- 무작위 표본만, 같은 기기 계열·같은 장소. 승인 마스크 62개 포기, 잎 161장.
- 색은 보정하지 않은 값이고, 모든 값은 **같은 잎 안에서** 그 잎의 기준색(초록 픽셀 L\\*a\\*b\\* 중앙값)과의 차이입니다.
- 판정은 없습니다. 내가 고른 상태 옆에 숫자만 놓았습니다. "이상 없음" 외의 상태는 개수가 너무 적어 "구분된다 / 안 된다"를 말할 수 없습니다.
- 그림은 저장되어 있어 그대로 보입니다. 셀을 다시 돌리려면 ipykernel이 필요합니다.
- 사진과 함께 보는 곳: `S2_report_leaf.html`. 다시 만들기: `python -m phone_analysis.plant_state_notebook`"""),
("code", """import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image

ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "config" / "plant_state.json").exists())
sys.path.insert(0, str(ROOT))
from phone_analysis import plant_mask

cfg = plant_mask.load()
fl = cfg["features_leaf"]
plants = pd.read_csv(ROOT / fl["out_csv"]).copy()
leaves = pd.read_csv(ROOT / fl["out_leaf_csv"])
before = pd.read_csv(ROOT / cfg["features"]["out_csv"]).set_index("crop_id")   # plant unit, the first pass
answers = plant_mask.read_answers(ROOT / cfg["page"]["state_human_dir"], "plant_state")
plants["states"] = plants["crop_id"].map(lambda c: answers.get(c, {}).get("states", []))

plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False
STATE = {"brown_dry": "갈색·마른 부위", "yellow": "노란 부위", "pale": "옅은(바랜) 부위", "dark_spots": "어두운 점", "leaf_curl": "잎 말림", "none": "이상 없음", "unknown": "모르겠음"}
ORDER = [s for s in cfg["page"]["states"] if plants["states"].map(lambda v: s in v).any()]
GROUP = {"variegated": ("무늬종", "#e8912d"), "non_variegated": ("비무늬종", "#3b7dd8")}
COLOUR_STATES = {"brown_dry", "yellow", "pale"}
marked = plants[plants["states"].map(lambda v: bool(COLOUR_STATES & set(v)))]


def strip(ax, column, title, percent=True):
    \"\"\"One dot per plant, one row per state the owner ticked (a plant with two states is on two rows).\"\"\"
    rng = np.random.default_rng(0)
    for row, state in enumerate(ORDER):
        sel = plants[plants["states"].map(lambda v: state in v)]
        for group, (_, colour) in GROUP.items():
            v = sel.loc[sel["group"] == group, column].dropna()
            ax.scatter(v, row + rng.uniform(-0.22, 0.22, len(v)), s=26, color=colour, alpha=0.75, edgecolor="none")
        if len(sel):
            ax.plot([sel[column].median()] * 2, [row - 0.32, row + 0.32], color="black", lw=1.5)
    ax.set_yticks(range(len(ORDER)), [f"{STATE[s]} ({plants['states'].map(lambda v: s in v).sum()})" for s in ORDER])
    ax.invert_yaxis()
    ax.set_title(title, fontsize=10)
    ax.grid(axis="x", alpha=0.3)
    if percent:
        ax.xaxis.set_major_formatter(lambda x, _: f"{x:.0%}")


def legend(ax):
    for _, (name, colour) in GROUP.items():
        ax.scatter([], [], s=26, color=colour, label=name)
    ax.plot([], [], color="black", lw=1.5, label="중앙값")
    ax.legend(fontsize=8, loc="lower right")


print(len(plants), "plants,", len(leaves), "leaves, params", plants["params_sha256"].iloc[0][:12])"""),
("md", """## 1. 내가 고른 상태별 "벗어난 색 비율" (잎 안에서, 기준 k별)

점 하나 = 포기 하나. 검은 선 = 그 줄의 중앙값. 기준 k를 올리면 전체가 내려갈 뿐, 색 상태 줄이 따로 떨어지지 않습니다."""),
("code", """fig, axes = plt.subplots(2, 2, figsize=(12, 6.5), sharey=True)
for ax, k in zip(axes.flat, fl["offcolour_k"]):
    strip(ax, f"offcolour_share_k{k}", f"ΔE > {k}")
    ax.set_xlim(0, 1)
legend(axes.flat[0])
fig.tight_layout()"""),
("md", """## 2. 포기 단위 → 잎 단위로 바꾸면 값이 얼마나 달라졌나

대각선 아래 = 잎 단위에서 값이 내려간 포기. 이름이 붙은 점은 색 상태(갈색·마른 / 노란 / 옅은)를 고르신 세 포기입니다."""),
("code", """fig, axes = plt.subplots(1, 2, figsize=(11, 5.2))
for ax, k in zip(axes, (10, 20)):
    col = f"offcolour_share_k{k}"
    old = plants["crop_id"].map(before[col])
    for group, (name, colour) in GROUP.items():
        m = plants["group"] == group
        ax.scatter(old[m], plants.loc[m, col], s=28, color=colour, alpha=0.75, edgecolor="none", label=name)
    for i, r in marked.iterrows():
        ax.scatter(old[i], r[col], s=90, facecolor="none", edgecolor="black", lw=1.3)
        ax.annotate(r["crop_id"], (old[i], r[col]), xytext=(6, 6), textcoords="offset points", fontsize=8)
    top = max(old.max(), plants[col].max()) * 1.05
    ax.plot([0, top], [0, top], color="gray", lw=1, ls="--")
    ax.set_xlim(0, top); ax.set_ylim(0, top); ax.set_aspect("equal")
    ax.set_xlabel("포기 전체 기준 (이전)"); ax.set_ylabel("잎마다 재고 합침")
    ax.set_title(f"벗어난 색 비율, ΔE > {k}", fontsize=10)
    ax.xaxis.set_major_formatter(lambda x, _: f"{x:.0%}"); ax.yaxis.set_major_formatter(lambda x, _: f"{x:.0%}")
    ax.grid(alpha=0.3)
axes[0].legend(fontsize=8)
fig.tight_layout()"""),
("md", """## 3. 잎 사이의 차이

잎 전체가 변한 잎은 자기 자신이 기준이 되어 위의 비율에는 드러나지 않습니다. 그런 잎은 여기(잎 기준색끼리의 차이)에만 나타납니다. 잎이 한 장뿐인 포기는 0입니다."""),
("code", """fig, axes = plt.subplots(1, 2, figsize=(12, 3.8), sharey=True)
strip(axes[0], "leafref_dE_max", "잎 기준색이 포기 기준에서 떨어진 정도 ΔE (가장 먼 잎)", percent=False)
strip(axes[1], "leaf_max_k10", "잎별 벗어난 색 비율의 최대 (ΔE > 10)")
legend(axes[0])
fig.tight_layout()"""),
("md", """## 4. 무늬 나누기 — 지금 가장 큰 문제

무늬종 포기의 잎마다 "무늬"로 빠진 픽셀의 비율입니다. 거의 모든 잎이 둘로 나뉘고, 많게는 잎의 절반 이상이 측정에서 빠집니다. 이 방법은 처음부터 "가정, 확인 안 됨"으로 적어 둔 것입니다."""),
("code", """var = leaves[(leaves["group"] == "variegated") & leaves["measured"]]
two = var[var["tone"] == "two_tone"]
fig, axes = plt.subplots(1, 2, figsize=(12, 3.8))
axes[0].hist(two["pattern_share"], bins=np.linspace(0, 1, 21), color=GROUP["variegated"][1], edgecolor="white")
axes[0].axvline(two["pattern_share"].median(), color="black", lw=1.5)
axes[0].set_title(f"잎별 무늬 비율: 무늬종 잎 {len(var)}장 중 {len(two)}장이 두 색으로 나뉨 (검은 선 = 중앙값)", fontsize=10)
axes[0].set_xlabel("그 잎에서 무늬로 빠진 픽셀의 비율"); axes[0].set_ylabel("잎 수")
axes[0].xaxis.set_major_formatter(lambda x, _: f"{x:.0%}")
measured = leaves[leaves["measured"]]
axes[1].boxplot([measured.loc[measured["group"] == g, "offcolour_share_k10"] for g in GROUP], tick_labels=[f"{n} 잎 ({(measured['group'] == g).sum()})" for g, (n, _) in GROUP.items()], vert=False, widths=0.5)
axes[1].set_title("잎별 벗어난 색 비율 (ΔE > 10)", fontsize=10)
axes[1].xaxis.set_major_formatter(lambda x, _: f"{x:.0%}"); axes[1].grid(axis="x", alpha=0.3)
fig.tight_layout()"""),
("md", """## 5. 무늬 나누기를 거치지 않은 값 (색과 모양)

`plant_state_extra.csv`의 값입니다. 색 값은 모든 쓸 픽셀로 쟀고(무늬 안 나눔), 모양은 마스크만으로 쟀습니다. 밝기 계열은 사진 조명에 따라 움직이는 값입니다(보정 없음)."""),
("code", """extra = pd.read_csv(ROOT / cfg["features_extra"]["out_csv"]).drop(columns=["group", "params_sha256"])
plants = plants.merge(extra, on="crop_id", how="left")
fig, axes = plt.subplots(2, 3, figsize=(14, 7), sharey=True)
for ax, (column, title) in zip(axes.flat, [("med_exg", "ExG 중앙값 (2g-r-b, 초록 정도)"), ("med_val", "명도 V 중앙값 (조명에 따라 움직임)"), ("spread_exg", "잎 사이 ExG 차이 (최대-최소)"),
                                           ("solidity_min", "가장 오목한 잎의 solidity (1 = 볼록)"), ("aspect_max", "가장 긴 잎의 긴 변/짧은 변"), ("plant_solidity", "포기 전체 solidity")]):
    strip(ax, column, title, percent=False)
legend(axes.flat[0])
fig.tight_layout()"""),
("md", """## 6. 색 상태를 고르신 세 포기 — 사진, 벗어난 색, 무늬로 나눈 픽셀

벗어난 색 그림: 흰 선 = 승인 마스크, 색칠 = 그 잎의 기준색에서 ΔE 10 넘게 벗어난 픽셀(빨강 갈색 쪽 / 노랑 노란 쪽 / 하늘 옅은 쪽 / 보라 어두운 쪽 / 분홍 그 밖). 다른 포기를 보려면 아래 `SHOW`를 바꾸고 셀을 다시 돌리세요."""),
("code", """SHOW = list(marked["crop_id"])
check = ROOT / fl["check_dir"]
kinds = [("_photo", "사진 + 승인 마스크"), ("", "벗어난 색 (ΔE > 10)"), ("_pattern", "무늬로 나눈 픽셀")]
fig, axes = plt.subplots(len(SHOW), 3, figsize=(13, 4.4 * len(SHOW)), squeeze=False)
for row, crop_id in zip(axes, SHOW):
    r = plants.set_index("crop_id").loc[crop_id]
    for ax, (suffix, caption) in zip(row, kinds):
        path = check / f"{crop_id}{suffix}.jpg"
        ax.axis("off")
        if path.exists():
            image = Image.open(path); image.thumbnail((700, 700)); ax.imshow(image)
            ax.set_title(caption, fontsize=9)
        else:
            ax.set_title(caption + ": 없음 (비무늬종)", fontsize=9)
    row[0].set_title(f"{crop_id} · {GROUP[r['group']][0]} · {' + '.join(STATE[s] for s in r['states'])} · k10 {r['offcolour_share_k10']:.0%}, k20 {r['offcolour_share_k20']:.0%}\\n{kinds[0][1]}", fontsize=9, loc="left")
fig.tight_layout()"""),
]


def build(cfg: dict) -> None:
    target = common.REPO_ROOT / "runs" / cfg["run_id"] / NAME
    space, cells = {}, []
    for kind, source in CELLS:
        if kind == "md":
            cells.append(nbformat.v4.new_markdown_cell(source))
            continue
        out, cell = io.StringIO(), nbformat.v4.new_code_cell(source)
        space["print"] = lambda *a, **k: print(*a, **{**k, "file": out})
        exec(compile(source, "<cell>", "exec"), space)
        if out.getvalue():
            cell.outputs.append(nbformat.v4.new_output("stream", name="stdout", text=out.getvalue()))
        for number in plt.get_fignums():
            png = io.BytesIO()
            plt.figure(number).savefig(png, format="png", dpi=110)
            cell.outputs.append(nbformat.v4.new_output("display_data", data={"image/png": base64.b64encode(png.getvalue()).decode("ascii"), "text/plain": "<Figure>"}))
        plt.close("all")
        cells.append(cell)
    book = nbformat.v4.new_notebook(cells=cells, metadata={"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}, "language_info": {"name": "python"}})
    nbformat.write(book, target)
    print(json.dumps({"tool": "plant_state_notebook", "notebook": target.as_posix(), "cells": len(cells), "figures": sum(len([o for o in c.get("outputs", []) if o["output_type"] == "display_data"]) for c in cells)}))


if __name__ == "__main__":
    build(plant_mask.load())
