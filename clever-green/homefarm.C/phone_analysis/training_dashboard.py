"""Load finished detector training runs into an Optuna storage for Optuna Dashboard.

No hyperparameter search was run: every trial is one already-trained run
(5 CV folds + the final all-photo run), read from models/<detector>/<version>/.
Nothing under models/ is modified.

Two studies per detector:
  <detector>/<version> held-out AP50-95   folds only, value = last.pt own_val ap50_95 (as in models/registry.json)
  <detector>/<version> train box loss     folds + final, value = last-epoch train/box_loss
The final run has no held-out photos, so it is kept out of the AP study.

Usage:
  python -m phone_analysis.training_dashboard --models models --out runs/261125_optuna_dashboard/training_runs.db
  optuna-dashboard sqlite:///runs/261125_optuna_dashboard/training_runs.db
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import optuna
import yaml
from optuna.distributions import CategoricalDistribution
from optuna.trial import TrialState, create_trial

# Hyperparameters shown as trial params (the rest of args.yaml goes to user attrs).
PARAM_KEYS = ("model", "epochs", "batch", "imgsz", "optimizer", "lr0", "seed")
EPOCH_AP = "metrics/mAP50-95(B)"
EPOCH_LOSS = "train/box_loss"
LAST_EPOCH_ATTRS = ("metrics/precision(B)", "metrics/recall(B)", "metrics/mAP50(B)", EPOCH_AP)


def read_run(run_dir: Path) -> dict:
    """Read one run folder (fold_N or final)."""
    with open(run_dir / "results.csv", newline="") as f:
        epochs = [{k.strip(): float(v) for k, v in row.items()} for row in csv.DictReader(f)]
    args = yaml.safe_load((run_dir / "args.yaml").read_text(encoding="utf-8"))
    val_path = run_dir / "val_metrics.json"
    val = json.loads(val_path.read_text(encoding="utf-8")) if val_path.exists() else None
    return {"name": run_dir.name, "epochs": epochs, "args": args, "val": val}


def _trial(run: dict, value: float, column: str, attrs: dict, param_choices: dict):
    params = {"run": run["name"], **{k: run["args"][k] for k in PARAM_KEYS}}
    return create_trial(
        state=TrialState.COMPLETE,
        value=value,
        params=params,
        distributions={k: CategoricalDistribution(param_choices[k]) for k in params},
        intermediate_values={int(e["epoch"]): e[column] for e in run["epochs"]},
        user_attrs=attrs,
    )


def _choices(runs: list[dict]) -> dict:
    """Observed values per param, so every trial of a study shares one search space."""
    out = {"run": [r["name"] for r in runs]}
    for k in PARAM_KEYS:
        out[k] = list(dict.fromkeys(r["args"][k] for r in runs))
    return out


def _new_study(storage: str, name: str, direction: str):
    try:
        optuna.delete_study(study_name=name, storage=storage)
    except KeyError:
        pass
    return optuna.create_study(study_name=name, storage=storage, direction=direction)


def load_version(version_dir: Path, storage: str) -> list[str]:
    """Create the two studies for one models/<detector>/<version> folder."""
    runs = [read_run(d) for d in sorted(version_dir.iterdir()) if (d / "results.csv").exists()]
    folds = [r for r in runs if r["val"] is not None]
    label = f"{version_dir.parent.name}/{version_dir.name}"
    names = []

    if folds:
        study = _new_study(storage, f"{label} held-out AP50-95", "maximize")
        choices = _choices(folds)
        for r in folds:
            best = r["val"]["scores"]["best.pt"]["own_val"]["all"]
            last = r["val"]["scores"]["last.pt"]["own_val"]["all"]
            attrs = {
                "last_pt_ap50": last["ap50"],
                "best_pt_ap50": best["ap50"],
                "best_pt_ap50_95": best["ap50_95"],
                "n_train": r["val"]["n_train"],
                "n_val": r["val"]["n_val"],
                "label_source": r["val"]["label_source"],
            }
            study.add_trial(_trial(r, last["ap50_95"], EPOCH_AP, attrs, choices))
        study.set_user_attr("note", "value = last.pt ap50_95 on the fold's own held-out photos, the weights "
                                    "models/registry.json scores (best.pt was picked on those same photos); "
                                    "curve = per-epoch mAP50-95 from results.csv")
        names.append(study.study_name)

    study = _new_study(storage, f"{label} train box loss", "minimize")
    choices = _choices(runs)
    for r in runs:
        last_epoch = r["epochs"][-1]
        attrs = {f"last_epoch {k}": last_epoch[k] for k in LAST_EPOCH_ATTRS}
        attrs["held_out_val"] = r["val"] is not None
        study.add_trial(_trial(r, last_epoch[EPOCH_LOSS], EPOCH_LOSS, attrs, choices))
    study.set_user_attr("note", "value = last-epoch train/box_loss. The 'final' run validated on "
                                "photos it trained on, so its last_epoch metrics are not held-out scores.")
    names.append(study.study_name)
    return names


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--models", type=Path, default=Path("models"))
    ap.add_argument("--out", type=Path, required=True, help="SQLite file to write")
    a = ap.parse_args()

    a.out.parent.mkdir(parents=True, exist_ok=True)
    storage = f"sqlite:///{a.out.resolve().as_posix()}"
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    for version_dir in sorted(p for p in a.models.glob("*/*") if p.is_dir()):
        for name in load_version(version_dir, storage):
            print("study:", name)
    print("storage:", storage)


if __name__ == "__main__":
    main()
