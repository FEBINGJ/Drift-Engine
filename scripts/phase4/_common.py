"""Shared paths and helpers for the Phase 4 scripts. Every script can be run from any folder.

Phase 4 runs on the CERT features by default (`--profile cert`). `--profile workspace` runs the very same code on the
simulated Google Workspace data from Phase 3.5, which is a quick way to see the models work on a second platform.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

KEYS = ["org_id", "user_id", "date"]
SEED = 7


def paths(root=None, profile="cert"):
    root = os.path.abspath(root or ROOT)
    proc = os.path.join(root, "data", "processed")
    if profile == "workspace":
        base, mdir, out = os.path.join(proc, "workspace_sim"), os.path.join(proc, "models_workspace"), "phase4_workspace"
        config = None
    else:
        base, mdir, out = os.path.join(proc, "features"), os.path.join(proc, "models"), "phase4"
        config = os.path.join(proc, "scores", "scoring_config.json")
    return {
        "root": root, "profile": profile,
        "features": os.path.join(base, "user_day_features.csv.gz"),
        "labels": os.path.join(base, "user_day_labels.csv.gz"),
        "config": config,
        "models": mdir,
        "keys": os.path.join(mdir, "dataset_keys.csv.gz"),
        "matrices": os.path.join(mdir, "dataset_matrices.npz"),
        "split": os.path.join(mdir, "split.json"),
        "scores": os.path.join(mdir, "model_scores.csv.gz"),
        "training": os.path.join(mdir, "training_summary.json"),
        "scaler": os.path.join(mdir, "raw_scaler.json"),
        "out": os.path.join(root, "outputs", out),
    }


def fail(msg):
    print(f"\nSTOP: {msg}")
    sys.exit(1)


def need(p, *keys, hint="Run the earlier steps first."):
    for k in keys:
        if not os.path.isfile(p[k]):
            fail(f"{p[k]} not found. {hint}")


def load_cfg(p):
    """The DriftConfig Phase 3 used (scoring_config.json) so Phase 4 sees exactly the same scored days."""
    from engine.baseline.profile import DriftConfig
    if p.get("config") and os.path.isfile(p["config"]):
        return DriftConfig(**json.load(open(p["config"])))
    if p.get("config"):
        print(f"NOTE: {p['config']} not found; using the default Phase 3 settings.")
    return DriftConfig()


def read_table(path):
    import pandas as pd
    df = pd.read_csv(path, dtype={"user_id": str, "group": str, "org_id": str})
    if "group" in df.columns:
        df["group"] = df["group"].fillna("")
    return df


def load_dataset(p):
    """keys (one row per scored user-day, with split and labels) and the two matrices."""
    import numpy as np
    keys = read_table(p["keys"])
    z = np.load(p["matrices"], allow_pickle=False)
    return keys, z["raw"], z["personal"], [str(x) for x in z["features"]]


# the detectors compared, in display order: (column in model_scores.csv.gz, label, colour)
DETECTORS = [
    ("rule_score", "Fixed rules", "#9a9a9a"),
    ("phase3", "Phase 3 engine (statistical)", "#d6453d"),
    ("ae_personal", "Autoencoder on personal deviations", "#1f6f8b"),
    ("ae_raw", "Autoencoder on raw behaviour", "#7fb5c9"),
    ("if_personal", "Isolation Forest on personal deviations", "#e08a1e"),
    ("if_raw", "Isolation Forest on raw behaviour", "#f2c27a"),
    ("xgb_personal", "XGBoost (uses labels) on personal deviations", "#6a4c93"),
    ("xgb_raw", "XGBoost (uses labels) on raw behaviour", "#b8a1d6"),
]


def check_aligned(keys, scores, split):
    """Stop if the model scores do not belong to the current dataset and split (step 1 was re-run without step 2)."""
    import numpy as np
    same = (len(keys) == len(scores)
            and (keys[KEYS].to_numpy() == scores[KEYS].to_numpy()).all()
            and (keys["split"].to_numpy() == scores["split"].to_numpy()).all())
    if not same:
        fail("model_scores.csv.gz does not match the current dataset (step 1 was run again after step 2). "
             "Run step2_train.py again.")
    d = scores["date"].astype(str)
    if (scores.loc[scores["split"] == "test", "date"].astype(str).min() != split["cutoff"]
            or not np.all(d[scores["split"] != "test"] < split["cutoff"])):
        fail("split.json does not match the scores. Run steps 1 and 2 again.")
