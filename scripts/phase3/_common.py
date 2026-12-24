"""Shared paths and helpers for the Phase 3 scripts. Every script can be run from any folder."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

KEYS = ["org_id", "user_id", "date"]


def paths(root=None):
    root = os.path.abspath(root or ROOT)
    proc = os.path.join(root, "data", "processed")
    feat = os.path.join(proc, "features")
    sc = os.path.join(proc, "scores")
    return {
        "root": root,
        "features": os.path.join(feat, "user_day_features.csv.gz"),
        "labels": os.path.join(feat, "user_day_labels.csv.gz"),
        "scores_dir": sc,
        "scores": os.path.join(sc, "user_day_scores.csv.gz"),
        "config": os.path.join(sc, "scoring_config.json"),
        "summary": os.path.join(sc, "scoring_summary.json"),
        "out": os.path.join(root, "outputs", "phase3"),
    }


def fail(msg):
    print(f"\nSTOP: {msg}")
    sys.exit(1)


def load_inputs(p, need_scores=True):
    import pandas as pd
    for k in ("features", "labels") + (("scores",) if need_scores else ()):
        if not os.path.isfile(p[k]):
            fail(f"{p[k]} not found. Run the earlier steps first (Phase 2 for features, Phase 3 step 1 for scores).")
    feats = pd.read_csv(p["features"], dtype={"group": str})
    feats["group"] = feats["group"].fillna("")
    labels = pd.read_csv(p["labels"])
    scores = pd.read_csv(p["scores"], dtype={"top_factors": str}) if need_scores else None
    if scores is not None:
        scores["top_factors"] = scores["top_factors"].fillna("")
    return feats, labels, scores
