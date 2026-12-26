"""Step 1 - build the model inputs and split the calendar into past (train, validation) and future (test).

    python scripts/phase4/step1_prepare.py [--profile cert] [--test-frac 0.4] [--val-frac 0.15]

Takes the Phase 2 feature table and the Phase 3 scoring settings and produces, for every scored user-day:
  raw       the day's behaviour numbers          personal   the Phase 3 deviations from the user's own baseline
plus the Phase 3 engine score and the fixed-rule score on the same days, and a time-based split.
Labels are copied in so they can be used LATER to measure results (and by XGBoost, on the training period only).
Writes data/processed/models/ (dataset_keys.csv.gz, dataset_matrices.npz, split.json).
"""
import argparse
import json
import os
import time

import numpy as np
import pandas as pd

from _common import KEYS, fail, load_cfg, need, paths, read_table
from engine.drift.rules import fit_limits, rule_scores
from engine.drift.scoring import score_users
from engine.models.representation import build_frame
from engine.models.splits import make_split


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--profile", default="cert", choices=["cert", "workspace"])
    ap.add_argument("--test-frac", type=float, default=0.4, help="share of the calendar kept for testing (the latest days)")
    ap.add_argument("--val-frac", type=float, default=0.15, help="share of the pre-test period used for early stopping")
    ap.add_argument("--personal-transform", default="sqrt", choices=["sqrt", "none"],
                    help="how the 0-to-1 personal deviations are shown to the models (see engine/models/representation.py)")
    a = ap.parse_args()
    p = paths(a.root, a.profile)
    need(p, "features", "labels", hint="Finish the earlier phases first (Phase 2 for cert, Phase 3.5 step 3 for workspace).")
    cfg = load_cfg(p)
    t0 = time.time()
    feats = read_table(p["features"])
    labels = read_table(p["labels"])

    frame = build_frame(feats, cfg, a.profile)
    if frame.n == 0 or not frame.scored.any():
        fail("no scored user-days. The data is shorter than the Phase 3 warm-up.")
    sc = frame.scored
    keys = frame.keys[sc].reset_index(drop=True)
    raw, pers = frame.raw[sc], frame.personal(a.personal_transform)[sc]

    # Phase 3 engine and fixed rules on the same days
    s3 = score_users(feats, cfg, a.profile)
    keys = keys.merge(s3[KEYS + ["score_raw"]].rename(columns={"score_raw": "phase3"}), on=KEYS, how="left", validate="1:1")
    split = make_split(keys["date"], a.test_frac, a.val_frac)
    m = split.masks(keys["date"])
    keys["split"] = np.select([m["train"], m["val"]], ["train", "val"], default="test")

    # fixed-rule limits are fitted on the TRAINING period only, like every other model
    train_feats = feats[feats["date"].astype(str) < split.val_start]
    limits = fit_limits(train_feats, profile=a.profile)
    keys = keys.merge(rule_scores(feats, limits)[KEYS + ["rule_score"]], on=KEYS, how="left", validate="1:1")
    keys = keys.merge(labels[KEYS + ["is_insider", "in_window"]], on=KEYS, how="left", validate="1:1")
    n_unlabelled = int(keys["in_window"].isna().sum())
    if n_unlabelled:
        print(f"NOTE: {n_unlabelled} scored days have no row in the labels file; they are treated as normal days.")
    keys[["is_insider", "in_window"]] = keys[["is_insider", "in_window"]].fillna(0).astype(int)
    for stale in (p["scores"], p["training"], p["scaler"]):  # results of an older run no longer match this split
        if os.path.isfile(stale):
            os.remove(stale)

    os.makedirs(p["models"], exist_ok=True)
    keys.to_csv(p["keys"], index=False, compression="gzip")
    np.savez_compressed(p["matrices"], raw=raw.astype(np.float32), personal=pers.astype(np.float32),
                        features=np.array(frame.features))
    json.dump({**split.to_dict(), "test_frac": a.test_frac, "val_frac": a.val_frac, "profile": a.profile, "personal_transform": a.personal_transform,
               "drift_config": cfg.to_dict()}, open(p["split"], "w"), indent=2)

    print(f"Scored user-days: {len(keys):,} from {keys['user_id'].nunique()} users in {keys['org_id'].nunique()} organisation(s)"
          f"   ({time.time() - t0:.0f} s)")
    print(f"Inputs: raw {raw.shape[1]} columns, personal {pers.shape[1]} columns (spike + drift of {len(frame.features)} features)\n")
    print(f"{'part':6} {'from':>11} {'to':>11} {'user-days':>10} {'insider-window days':>20} {'insiders with window days':>26}")
    for part in ("train", "val", "test"):
        d = keys[keys["split"] == part]
        w = d[d["in_window"] == 1]
        print(f"{part:6} {d['date'].min():>11} {d['date'].max():>11} {len(d):>10,} {len(w):>20,} {w['user_id'].nunique():>26}")
    ins_all = keys.loc[keys["is_insider"] == 1, "user_id"].nunique()
    ins_test = keys[(keys["split"] == "test") & (keys["in_window"] == 1)]["user_id"].nunique()
    print(f"\nInsiders with scored days: {ins_all}.  Insiders whose malicious window reaches the test period: {ins_test} "
          f"(only these can be evaluated).")
    pos_train = int(keys[keys["split"] == "train"]["in_window"].sum())
    if pos_train < 20:
        print(f"NOTE: only {pos_train} labelled malicious days in the training period. XGBoost (the one model that uses "
              f"labels) needs at least 10 and is skipped otherwise; the other models do not use labels.")
    if ins_test == 0:
        print("WARNING: no insider window reaches the test period, so detection cannot be measured. "
              "Try a smaller --test-frac (for example 0.3).")
    print("\nNext: python scripts/phase4/step2_train.py" + (" --profile workspace" if a.profile == "workspace" else ""))


if __name__ == "__main__":
    main()
