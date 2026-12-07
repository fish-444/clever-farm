"""Hidden petiole stretches: a scoring frame and two baselines (owner request 2026-11-29, C39 addendum).

  python -m phone_analysis.occlusion cases   # synthetic gaps cut out of the owner's fully visible petiole lines
  python -m phone_analysis.occlusion score   # each method's predicted hidden path against the cut-out truth

Why synthetic: a stretch hidden behind a leaf has no truth in a single photo. So a petiole the owner marked
`whole_visible` (plant base to blade, nothing hidden) is cut: a declared stretch is removed, the two visible pieces stay,
and a method must draw the removed stretch from the pieces alone. The removed stretch is the truth. This flatters any
method (the gap has a clean edge, both pieces are known to be the same petiole, the owner's line is a smooth
polyline), so the scores are an upper bound for real occlusions; multi-view photos (capture guide) are the later check.

Every predicted stretch is an `inferred` hypothesis (prompt 6.1): it is stored apart from the visible geometry and never
edits a visible mask. Methods now: `straight` (chord between the piece ends) and `hermite` (cubic Hermite curve that
continues both pieces' end directions). A cost path on an organ-probability map and a learned model come later and are
scored on the same cases. All values are image-plane pixels; nothing is metric.
"""

import hashlib
import json
from pathlib import Path

import numpy as np

from phone_analysis import common, organs

METHODS = ("straight", "hermite")


# ---------------------------------------------------------------- polyline helpers
def resample(points, step: float = 1.0) -> np.ndarray:
    """A polyline [[x, y], ...] resampled every `step` px of arc length (ends kept)."""
    p = np.asarray(points, np.float64).reshape(-1, 2)
    seg = np.hypot(*np.diff(p, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    if s[-1] == 0:
        return p[:1]
    t = np.append(np.arange(0.0, s[-1], step), s[-1])
    return np.stack([np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])], axis=1)


def arc_length(p: np.ndarray) -> float:
    return float(np.hypot(*np.diff(p, axis=0).T).sum()) if len(p) > 1 else 0.0


def cut(line: np.ndarray, centre_share: float, gap_share: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A resampled line (1 px steps) -> (piece before the gap, the removed stretch incl. its two ends, piece after)."""
    n = len(line) - 1
    a = int(round((centre_share - gap_share / 2) * n))
    b = int(round((centre_share + gap_share / 2) * n))
    return line[:a + 1], line[a:b + 1], line[b:]


def end_direction(piece: np.ndarray, at_end: bool, window_px: float) -> np.ndarray:
    """Unit direction of a piece at one end, from the last `window_px` of arc (pointing out of the piece)."""
    k = max(1, min(len(piece) - 1, int(round(window_px))))
    v = piece[-1] - piece[-1 - k] if at_end else piece[0] - piece[k]
    norm = np.hypot(*v)
    return v / norm if norm > 0 else np.zeros(2)


def predict(method: str, before: np.ndarray, after: np.ndarray, window_px: float) -> np.ndarray:
    """The hidden stretch from the end of `before` to the start of `after`, as a 1 px polyline."""
    p0, p1 = before[-1], after[0]
    chord = float(np.hypot(*(p1 - p0)))
    if method == "straight" or chord == 0:
        return resample([p0, p1])
    if method == "hermite":
        t0 = end_direction(before, True, window_px) * chord           # leaving the base-side piece
        t1 = -end_direction(after, False, window_px) * chord          # entering the blade-side piece
        t = np.linspace(0, 1, max(2, int(chord * 1.5)))[:, None]
        h00, h10, h01, h11 = 2 * t ** 3 - 3 * t ** 2 + 1, t ** 3 - 2 * t ** 2 + t, -2 * t ** 3 + 3 * t ** 2, t ** 3 - t ** 2
        return resample(h00 * p0 + h10 * t0 + h01 * p1 + h11 * t1)
    raise ValueError(f"unknown method {method}")


def distances(truth: np.ndarray, guess: np.ndarray) -> np.ndarray:
    """For every truth point, the distance to the nearest guess point (both 1 px polylines)."""
    out = np.empty(len(truth))
    for i in range(0, len(truth), 512):
        chunk = truth[i:i + 512]
        out[i:i + 512] = np.sqrt(((chunk[:, None, :] - guess[None]) ** 2).sum(axis=2)).min(axis=1)
    return out


def score(truth: np.ndarray, guess: np.ndarray, width_px: float) -> dict:
    d = distances(truth, guess)
    back = distances(guess, truth)
    hidden = arc_length(truth)
    return {"hidden_length_px": hidden, "mean_px": float(d.mean()), "max_px": float(max(d.max(), back.max())),
            "mean_over_width": float(d.mean() / width_px), "max_over_hidden_length": float(max(d.max(), back.max()) / hidden) if hidden else None,
            "length_ratio": float(arc_length(guess) / hidden) if hidden else None,
            "within_half_width_share": float((d <= width_px / 2).mean())}


# ---------------------------------------------------------------- cases and scores
def _cfg() -> tuple[dict, dict]:
    cfg = organs.load()
    if "occlusion" not in cfg:
        raise SystemExit("config/organs.json has no `occlusion` block")
    return cfg, cfg["occlusion"]


def _out(oc: dict) -> Path:
    return common.REPO_ROOT / "runs" / oc["run_id"]


def params_sha256(oc: dict) -> str:
    return hashlib.sha256(json.dumps({k: v for k, v in oc.items() if not k.startswith("_")}, sort_keys=True).encode()).hexdigest()


def declare(oc: dict) -> None:
    contract = _out(oc) / "CONTRACT.md"
    sha = params_sha256(oc)
    if not contract.exists():
        body = json.dumps({k: v for k, v in oc.items() if not k.startswith("_")}, ensure_ascii=False, indent=1)
        organs.write_new(contract, f"""# CONTRACT — {oc['run_id']} (hidden petiole stretches: synthetic gaps, baselines)

Written before any case was cut or scored. Owner request 2026-11-29 (C39 addendum). params_sha256: {sha}
Truth = a stretch cut out of a petiole the owner marked whole_visible; methods see only the two remaining pieces.
This flatters every method (clean gap ends, pieces known to belong together, smooth owner polylines): the scores are an
upper bound for real occlusions. Predicted stretches are `inferred` hypotheses. No threshold is declared: numbers only.

{body}
""", text=True)
    elif f"params_sha256: {sha}" not in contract.read_text(encoding="utf-8"):
        raise SystemExit(f"{contract} declares other parameters; a change is a new run_id")


def cases() -> dict:
    cfg, oc = _cfg()
    declare(oc)
    by_item = {i["item_id"]: i for i in organs._sample_items(cfg)}
    out, lines = [], 0
    for item_id, answer in sorted(organs.read_answers(cfg).items()):
        crop = by_item[item_id]["crop"] if item_id in by_item else answer["crop"]
        for a in answer.get("axial", []):
            if a["organ"] != "petiole" or not a.get("whole_visible") or len(a["points"]) < 2:
                continue
            line = resample(np.asarray(a["points"], float) + crop[:2])            # photo pixels
            length = arc_length(line)
            if length < oc["min_line_length_widths"] * a["width_px"]:
                continue
            lines += 1
            for centre in oc["gap_centre_shares"]:
                for gap in oc["gap_length_shares"]:
                    if centre - gap / 2 < oc["min_piece_share"] or centre + gap / 2 > 1 - oc["min_piece_share"]:
                        continue
                    before, hidden, after = cut(line, centre, gap)
                    out.append({"case_id": f"{item_id}|{a['axial_id']}|c{centre}|g{gap}", "item_id": item_id, "axial_id": a["axial_id"],
                                "width_px": a["width_px"], "line_length_px": length, "gap_centre_share": centre, "gap_length_share": gap,
                                "before": before.round(2).tolist(), "hidden_truth": hidden.round(2).tolist(), "after": after.round(2).tolist()})
    target = _out(oc) / f"cases_{organs._key8(json.dumps([c['case_id'] for c in out]))}.json"
    if not target.exists():
        organs.write_new(target, {"run_id": oc["run_id"], "params_sha256": params_sha256(oc), "coordinates": "photo pixels",
                                  "lines": lines, "cases": out})
    return {"whole_visible_lines": lines, "cases": len(out), "file": target.relative_to(common.REPO_ROOT).as_posix()}


def score_cases() -> dict:
    cfg, oc = _cfg()
    declare(oc)
    files = sorted(_out(oc).glob("cases_*.json"), key=lambda p: p.stat().st_mtime)
    if not files:
        raise SystemExit("run `python -m phone_analysis.occlusion cases` first")
    doc = organs._json(files[-1])
    rows = []
    for c in doc["cases"]:
        before, truth, after = (np.asarray(c[k]) for k in ("before", "hidden_truth", "after"))
        window = max(oc["tangent_window_widths"] * c["width_px"], oc["tangent_window_min_px"])
        for method in oc["methods"]:
            guess = predict(method, before, after, window)
            rows.append({"case_id": c["case_id"], "method": method, "status": "inferred", "gap_length_share": c["gap_length_share"],
                         **score(truth, guess, c["width_px"])})
    summary = {}
    for method in oc["methods"]:
        for gap in sorted({r["gap_length_share"] for r in rows}):
            part = [r for r in rows if r["method"] == method and r["gap_length_share"] == gap]
            summary.setdefault(method, {})[f"gap {gap}"] = {"n": len(part), **{f"{k}_med": float(np.median([r[k] for r in part]))
                                                                                for k in ("mean_px", "max_px", "mean_over_width", "within_half_width_share", "length_ratio")}}
    target = _out(oc) / f"scores_{files[-1].stem.split('_', 1)[1]}.json"
    if not target.exists():
        organs.write_new(target, {"cases_file": files[-1].name, "note": "image-plane pixels; synthetic gaps flatter every method", "summary": summary, "rows": rows})
    return {"cases": len(doc["cases"]), "summary": summary}


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser("occlusion", "Hidden petiole stretches: synthetic gaps and baselines (numbers, no verdict).")
    parser.add_argument("step", choices=["cases", "score"])
    return common.run_cli("occlusion", parser, lambda args: (common.EXIT_OK, {"step": args.step, **(cases() if args.step == "cases" else score_cases())}), argv)


if __name__ == "__main__":
    raise SystemExit(main())
