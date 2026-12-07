"""The S2 leaf-unit values as an Optuna study, for the Optuna Dashboard extension of VS Code.

  python -m phone_analysis.plant_state_optuna   # -> runs/<run_id>/S2_leaf_values.db (rebuilt each time; a view, not data)

One trial = one approved plant (62). Values the dashboard shows as parameters = the measured values (leaf unit + extras);
objective value = the off-colour share at k = 10 (leaf unit). Owner state, group and ids are user attributes, and
`owner_state` / `group` are also categorical parameters so the dashboard can colour and slice by them.
It computes nothing new and writes no verdict. The "importance" panels only say which values move the k=10 share;
they say nothing about the owner's states (3 colour-state plants, 6 leaf-curl plants).
"""

import shutil
import tempfile
from pathlib import Path

import optuna
import pandas as pd

from phone_analysis import common, plant_mask

# values shown as parameters: (column, file) with file 'leaf' = plant_state_leafunit.csv, 'extra' = plant_state_extra.csv
VALUES = [("offcolour_share_k5", "leaf"), ("offcolour_share_k15", "leaf"), ("offcolour_share_k20", "leaf"), ("leaf_max_k10", "leaf"), ("leafref_dE_max", "leaf"),
          ("pattern_share", "leaf"), ("toward_yellow_k10", "leaf"), ("toward_brown_k10", "leaf"), ("toward_pale_k10", "leaf"), ("toward_dark_k10", "leaf"),
          ("edge_share_k10", "leaf"), ("inside_share_k10", "leaf"), ("dE_p95", "leaf"), ("ref_L", "leaf"), ("ref_a", "leaf"), ("ref_b", "leaf"),
          ("med_exg", "extra"), ("med_g", "extra"), ("med_val", "extra"), ("med_sat", "extra"), ("med_L", "extra"), ("std_exg", "extra"), ("spread_exg", "extra"),
          ("solidity_min", "extra"), ("solidity_med", "extra"), ("aspect_max", "extra"), ("circularity_med", "extra"), ("area_largest_share", "extra"), ("plant_solidity", "extra")]
OBJECTIVE = "offcolour_share_k10"


def build(cfg: dict) -> None:
    root = common.REPO_ROOT
    leaf = pd.read_csv(root / cfg["features_leaf"]["out_csv"]).set_index("crop_id")
    extra = pd.read_csv(root / cfg["features_extra"]["out_csv"]).set_index("crop_id")
    answers = plant_mask.read_answers(root / cfg["page"]["state_human_dir"], "plant_state")
    frames = {"leaf": leaf, "extra": extra}
    owner = {c: "+".join(answers[c]["states"]) if c in answers and answers[c]["states"] else "(no answer)" for c in leaf.index}
    distributions = {}
    for name, source in VALUES:
        column = frames[source][name].dropna()
        low, high = float(column.min()), float(column.max())
        distributions[name] = optuna.distributions.FloatDistribution(low, high if high > low else low + 1e-9)
    distributions["owner_state"] = optuna.distributions.CategoricalDistribution(sorted(set(owner.values())))
    distributions["group"] = optuna.distributions.CategoricalDistribution(sorted(set(leaf["group"])))

    work = Path(tempfile.mkdtemp(prefix="s2_optuna_"))
    tmp = work / "S2_leaf_values.db"
    study = optuna.create_study(study_name=f"S2 leaf values {cfg['run_id']} (1 trial = 1 plant, value = off-colour share at k10)", direction="maximize",
                                storage=f"sqlite:///{tmp.as_posix()}")
    study.set_user_attr("what", "S2 leaf-unit values of the approved plants of the random sample; not data, a view; no verdict")
    study.set_user_attr("value", f"{OBJECTIVE} of plant_state_leafunit.csv (share of measured pixels with dE2000 > 10 to the leaf's own reference)")
    study.set_user_attr("importance_warning", "importance only explains the k10 share; it says nothing about the owner states (3 colour-state plants, 6 leaf-curl plants)")
    study.set_user_attr("params_sha256", {"leaf": str(leaf["params_sha256"].iloc[0]), "extra": str(extra["params_sha256"].iloc[0])})
    for crop_id in leaf.index:
        params = {n: float(frames[s].at[crop_id, n]) for n, s in VALUES if pd.notna(frames[s].at[crop_id, n])}
        params["owner_state"], params["group"] = owner[crop_id], str(leaf.at[crop_id, "group"])
        study.add_trial(optuna.trial.create_trial(
            params=params, distributions={k: distributions[k] for k in params}, value=float(leaf.at[crop_id, OBJECTIVE]),
            user_attrs={"crop_id": crop_id, "group": params["group"], "owner_state": params["owner_state"], "mask_verdict": str(leaf.at[crop_id, "mask_verdict"]),
                        "leaf_n": int(leaf.at[crop_id, "leaf_n"]), "photo": f"runs/{cfg['run_id']}/check_images_leaf/{crop_id}_photo.jpg",
                        "check_image": f"runs/{cfg['run_id']}/check_images_leaf/{crop_id}.jpg"}))
    target = root / "runs" / cfg["run_id"] / "S2_leaf_values.db"
    del study
    optuna.storages.get_storage(f"sqlite:///{tmp.as_posix()}")   # makes sure the file is flushed and closed
    shutil.copyfile(tmp, target)
    back = optuna.load_study(study_name=None, storage=f"sqlite:///{target.as_posix()}")
    print({"tool": "plant_state_optuna", "db": target.as_posix(), "trials": len(back.trials), "params": len(distributions), "best_value": round(back.best_value, 3)})


if __name__ == "__main__":
    build(plant_mask.load())
