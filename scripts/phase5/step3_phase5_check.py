"""Step 3 - the Phase 5 gate: did federated learning really keep the data local, and do the models reload and reproduce?

    python scripts/phase5/step3_phase5_check.py

The gate checks engineering facts. It does NOT demand that federated beats local-only: your numbers are in step 2's tables.
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

from _common import KEYS, load_json, paths, phase4_fingerprint, phase4_inputs
from engine.models.autoencoder import Autoencoder

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    a = ap.parse_args()
    p = paths(a.root)
    files = [p["scores"], p["summary"], p["thresholds"], p["rounds"], p["comm"],
             os.path.join(p["fed"], "federated_global.pt"), p["central_model"], p["matrices"],
             os.path.join(p["out"], "regime_comparison.csv"),
             os.path.join(p["out"], "1_federated_rounds.png"), os.path.join(p["out"], "2_regime_comparison.png")]
    print("Files")
    missing = [f for f in files if not os.path.isfile(f)]
    check("all Phase 5 files exist", not missing, "missing: " + ", ".join(os.path.basename(m) for m in missing) if missing else "")
    if missing:
        print("\nNOT READY: run steps 1 and 2 first.")
        sys.exit(1)
    keys, X, central = phase4_inputs(p)
    sc = pd.read_csv(p["scores"], dtype={"user_id": str, "org_id": str})
    summ = load_json(p["summary"])
    comm = pd.read_csv(p["comm"])
    rounds = pd.read_csv(p["rounds"])
    split4 = load_json(p["split"])
    local_files = [os.path.join(p["fed"], f"local_{o}.pt") for o in summ["orgs"]]
    if [f for f in local_files if not os.path.isfile(f)]:
        check("a local model file exists for every organisation", False)
        print("\nNOT READY: run step 1 again.")
        sys.exit(1)

    print("\nSame data and split as Phase 4")
    check("scores cover exactly Phase 4's user-days, in the same order",
          len(sc) == len(keys) and (sc[KEYS].to_numpy() == keys[KEYS].to_numpy()).all() and
          (sc["split"].to_numpy() == keys["split"].to_numpy()).all())
    check("same calendar cutoff as Phase 4", summ["cutoff"] == split4["cutoff"], summ["cutoff"])
    check("Phase 4's results are unchanged since step 1 ran", summ.get("phase4_fingerprint") == phase4_fingerprint(p))
    check("at least two organisations took part", len(summ["orgs"]) >= 2, ", ".join(summ["orgs"]))

    print("\nWhat travelled (communication log)")
    check("every message carried only arrays and numbers",
          set(comm["records"]) <= {"arrays,config", "arrays,metrics", "metrics", "arrays"}, ", ".join(sorted(set(comm["records"]))))
    tr = comm[comm["type"] == "train"]
    down, up = tr[tr["direction"] == "down"]["bytes"], tr[tr["direction"] == "up"]["bytes"]
    one = summ["n_params"] * 4
    check("every training message is exactly one set of model weights (float32)", (down == one).all() and (up == one).all(),
          f"{summ['n_params']:,} weights = {one:,} bytes each way")
    per_round = tr.groupby(["round", "organisation", "direction"]).size()
    check("one upload and one download per organisation per round", (per_round == 1).all() and
          tr["round"].nunique() == summ["rounds"], f"{summ['rounds']} rounds x {len(summ['orgs'])} organisations")
    check("total upload = rounds x organisations x one set of weights (no room for anything else)",
          summ["bytes_up"] == summ["rounds"] * len(summ["orgs"]) * one,
          f"{summ['bytes_up'] / 1e6:.1f} MB, independent of how many days each organisation has")

    print("\nModels")
    glob = Autoencoder.load(os.path.join(p["fed"], "federated_global.pt"))
    check("federated model reproduces its saved scores", np.allclose(glob.score(X), sc["federated"].to_numpy(), rtol=1e-4, atol=1e-6))
    central_ae = Autoencoder.load(p["central_model"])
    check("same architecture as the centralised model (so they can be compared)",
          [a.shape for a in glob.get_parameters()] == [a.shape for a in central_ae.get_parameters()],
          f"{sum(int(a.size) for a in glob.get_parameters()):,} weights")
    for o in summ["orgs"]:
        loc = Autoencoder.load(os.path.join(p["fed"], f"local_{o}.pt"))
        m = (sc["org_id"] == o).to_numpy()
        check(f"{o}: local model reproduces its saved scores", np.allclose(loc.score(X[m]), sc.loc[m, "local"].to_numpy(), rtol=1e-4, atol=1e-6))
    drop = (rounds["eval_loss"].iloc[0] - rounds["eval_loss"].min()) / rounds["eval_loss"].iloc[0]
    check("validation error fell by at least 5% during federated training (the models really learned)", drop >= 0.05,
          f"{rounds['eval_loss'].iloc[0]:.5f} -> {rounds['eval_loss'].min():.5f} (round {summ['best_round']}), {drop:.0%} lower")
    check("Phase 4 was prepared with the default input (sqrt)", summ.get("personal_transform", "sqrt") == "sqrt",
          f"transform '{summ.get('personal_transform', 'unknown')}'")
    check("all scores are finite", np.isfinite(sc[["local", "federated", "finetuned", "central"]].to_numpy()).all())
    thr = load_json(p["thresholds"])
    te = (sc["split"] == "test").to_numpy()
    rate = float((sc.loc[te, "federated"].to_numpy() >= sc.loc[te, "org_id"].map(thr["federated"]).to_numpy()).mean())
    print(f"        deployable threshold ({summ['alert_rate']:.0%} of validation days): alerts {rate:.1%} of test days for the federated model")
    ok = all(results)
    print("\n" + ("PHASE 5 COMPLETE" if ok else f"NOT COMPLETE: {results.count(False)} check(s) failed"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
