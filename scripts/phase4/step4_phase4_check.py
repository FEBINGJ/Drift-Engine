"""Step 4 - the Phase 4 gate: are the models built and honest? Prints PASS / FAIL lines and a final verdict.

    python scripts/phase4/step4_phase4_check.py [--profile cert]

The gate checks engineering facts (no peeking at the test period, models reload and reproduce their scores, the weights
can be exported for federated learning). It does NOT demand a particular accuracy: your numbers are what step 3 printed.
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

from _common import check_aligned, load_dataset, paths
from engine.evaluation.metrics import roc_auc
from engine.features.profiles import get_profile
from engine.models.autoencoder import Autoencoder
from engine.models.representation import RawScaler

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))


def warn(name, detail):
    print(f"  NOTE  {name}  ({detail})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--profile", default="cert", choices=["cert", "workspace"])
    a = ap.parse_args()
    p = paths(a.root, a.profile)
    need_files = [p["keys"], p["matrices"], p["split"], p["scores"], p["training"], p["scaler"],
                  os.path.join(p["models"], "ae_personal.pt"), os.path.join(p["models"], "ae_raw.pt"),
                  os.path.join(p["models"], "if_personal.joblib"), os.path.join(p["models"], "if_raw.joblib"),
                  os.path.join(p["out"], "model_comparison.csv"), os.path.join(p["out"], "1_roc.png"),
                  os.path.join(p["out"], "2_operating_curve.png"), os.path.join(p["out"], "autoencoder_explanations.csv")]
    print("Files")
    missing = [f for f in need_files if not os.path.isfile(f)]
    check("all Phase 4 files exist", not missing, "missing: " + ", ".join(os.path.basename(m) for m in missing) if missing else "")
    if missing:
        print("\nNOT READY: run steps 1 to 3 first.")
        sys.exit(1)

    keys, raw, pers, features = load_dataset(p)
    sc = pd.read_csv(p["scores"], dtype={"user_id": str, "org_id": str})
    split = json.load(open(p["split"]))
    summ = json.load(open(p["training"]))
    prof = get_profile(a.profile)

    check_aligned(keys, sc, split)
    print("\nSplit and leakage")
    tr, va, te = (sc["split"] == s for s in ("train", "val", "test"))
    check("train, validation and test are all non-empty", tr.any() and va.any() and te.any(),
          f"{int(tr.sum())} / {int(va.sum())} / {int(te.sum())} days")
    if not (tr.any() and va.any() and te.any()):
        print("\nNOT COMPLETE: one of train / validation / test is empty. Use other --test-frac / --val-frac in step 1.")
        sys.exit(1)
    check("train < validation < test in calendar order",
          sc.loc[tr, "date"].max() < sc.loc[va, "date"].min() <= sc.loc[va, "date"].max() < sc.loc[te, "date"].min(),
          f"cutoff {split['cutoff']}")
    check("every scored day has exactly one split", (tr | va | te).all() and len(sc) == len(keys))
    scaler = RawScaler.from_dict(json.load(open(p["scaler"])))
    ref = RawScaler(features, prof.kind_of).fit(raw[tr.to_numpy()])
    check("raw scaler was fitted on training days only", np.allclose(scaler.mean, ref.mean) and np.allclose(scaler.scale, ref.scale))
    if "xgb_personal" in sc.columns:
        xi = summ["models"]["xgb_personal"]
        check("XGBoost was trained on the training days only (no validation or test days)",
              xi.get("train_rows") == int(tr.sum()), f"{xi.get('train_rows')} days of {int(tr.sum())} training days")

    print("\nAutoencoder")
    X = {"raw": scaler.transform(raw), "personal": pers}
    for rep in ("personal", "raw"):
        ae = Autoencoder.load(os.path.join(p["models"], f"ae_{rep}.pt"))
        s2 = ae.score(X[rep])
        check(f"{rep}: reloaded model reproduces the saved scores", np.allclose(s2, sc[f"ae_{rep}"].to_numpy(), rtol=1e-4, atol=1e-6))
        h = summ["models"][f"ae_{rep}"]["history"]
        check(f"{rep}: reconstruction error went down during training", h["train"][-1] < h["train"][0],
              f"{h['train'][0]:.4f} -> {h['train'][-1]:.4f}")
        check(f"{rep}: scores are finite", np.isfinite(sc[f"ae_{rep}"]).all())
        gap = sc.loc[te, f"ae_{rep}"].mean() / max(sc.loc[tr, f"ae_{rep}"].mean(), 1e-12)
        if gap > 3:
            warn(f"{rep}: test error is {gap:.1f}x the training error", "behaviour in the test period differs a lot from the past")
        if rep == "personal":
            params = ae.get_parameters()
            twin = Autoencoder(ae.n_inputs, ae.cfg)
            twin.set_parameters(params)
            check("weights export and import (federated-learning ready)",
                  np.allclose(twin.score(X[rep][:200]), ae.score(X[rep][:200]), atol=1e-6) and len(params) == 12,
                  f"{len(params)} arrays, {sum(int(np.size(x)) for x in params):,} numbers")

    print("\nSanity of results (information, not pass/fail on accuracy)")
    t = sc[te]
    for c in ("ae_personal", "ae_raw", "if_personal", "if_raw", "phase3", "rule_score"):
        auc = roc_auc(t[c].dropna(), t.loc[t[c].notna(), "in_window"])
        print(f"        day AUC on the test period, {c}: {auc:.3f}")
    auc = roc_auc(t["ae_personal"], t["in_window"])
    if not (auc > 0.5):
        warn("the personal autoencoder ranks no better than chance here", "paste your step 3 table so we can look at why")
    ex = pd.read_csv(os.path.join(p["out"], "autoencoder_explanations.csv"))
    check("explanations exist for the insiders", len(ex) > 0, f"{len(ex)} insiders")

    ok = all(results)
    print("\n" + ("PHASE 4 COMPLETE" if ok else f"NOT COMPLETE: {results.count(False)} check(s) failed"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
