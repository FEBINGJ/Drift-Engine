"""Shared paths and helpers for the Phase 5 scripts. Every script can be run from any folder."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

KEYS = ["org_id", "user_id", "date"]
SEED = 7


def paths(root=None):
    root = os.path.abspath(root or ROOT)
    proc = os.path.join(root, "data", "processed")
    m4, fed = os.path.join(proc, "models"), os.path.join(proc, "federated")
    return {
        "root": root,
        # Phase 4 results this phase builds on
        "keys": os.path.join(m4, "dataset_keys.csv.gz"), "matrices": os.path.join(m4, "dataset_matrices.npz"),
        "split": os.path.join(m4, "split.json"), "central_scores": os.path.join(m4, "model_scores.csv.gz"),
        "central_model": os.path.join(m4, "ae_personal.pt"),
        # Phase 5 results
        "fed": fed,
        "scores": os.path.join(fed, "federated_scores.csv.gz"), "summary": os.path.join(fed, "federated_summary.json"),
        "thresholds": os.path.join(fed, "thresholds.json"), "rounds": os.path.join(fed, "rounds.csv"),
        "comm": os.path.join(fed, "communication_log.csv"),
        "out": os.path.join(root, "outputs", "phase5"),
    }


def fail(msg):
    print(f"\nSTOP: {msg}")
    sys.exit(1)


def need(p, *keys, hint="Run the earlier steps first."):
    for k in keys:
        if not os.path.isfile(p[k]):
            fail(f"{p[k]} not found. {hint}")


def read_table(path):
    import pandas as pd
    df = pd.read_csv(path, dtype={"user_id": str, "group": str, "org_id": str})
    if "group" in df.columns:
        df["group"] = df["group"].fillna("")
    return df


def phase4_fingerprint(p):
    """Short hash of the Phase 4 results Phase 5 builds on (split, input choice, centralised model's scores).

    Stored by step 1 and checked by steps 2 and 3, so results of an older Phase 4 run cannot be mixed with a newer one.
    """
    import hashlib
    import numpy as np
    h = hashlib.sha256()
    with open(p["split"], "rb") as f:
        h.update(f.read())
    z = read_table(p["central_scores"])["ae_personal"].to_numpy(dtype="float64")
    h.update(np.round(z, 9).tobytes())
    return h.hexdigest()[:16]


def load_json(path):
    import json
    with open(path) as f:
        return json.load(f)


def phase4_inputs(p):
    """Phase 4's dataset: keys (one row per scored user-day, with split and labels) and the personal-deviation matrix."""
    import numpy as np
    need(p, "keys", "matrices", "split", "central_scores", hint="Finish Phase 4 first (steps 1 and 2 of scripts/phase4).")
    keys = read_table(p["keys"])
    z = np.load(p["matrices"], allow_pickle=False)
    central = read_table(p["central_scores"])
    same = len(keys) == len(central) and (keys[KEYS].to_numpy() == central[KEYS].to_numpy()).all() \
        and (keys["split"].to_numpy() == central["split"].to_numpy()).all()
    if not same:
        fail("Phase 4's model_scores.csv.gz does not match its dataset (step 1 was run again after step 2). "
             "Run scripts/phase4/step2_train.py again.")
    return keys, z["personal"], central
