"""Step 2 - train the models on the PAST and score every day. Writes data/processed/models/.

    python scripts/phase4/step2_train.py [--profile cert] [--epochs 100] [--seed 7]

For each of the two inputs (raw, personal) it trains:
  Autoencoder       PyTorch, unsupervised, early stopping on the validation period
  Isolation Forest  scikit-learn, unsupervised
  XGBoost           supervised: the only model that reads labels, and only labels of TRAINING-period days
Nothing here touches the test period except to score it afterwards.
"""
import argparse
import json
import os
import time

import numpy as np
import pandas as pd

from _common import SEED, fail, load_dataset, need, paths
from engine.models.autoencoder import AEConfig, Autoencoder
from engine.models.baselines import fit_isolation_forest, fit_xgboost, isolation_scores, xgboost_scores
from engine.models.representation import RawScaler
from engine.features.profiles import get_profile


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--profile", default="cert", choices=["cert", "workspace"])
    ap.add_argument("--epochs", type=int, default=AEConfig().epochs)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--no-xgboost", action="store_true")
    a = ap.parse_args()
    p = paths(a.root, a.profile)
    need(p, "keys", "matrices", hint="Run step1_prepare.py first.")
    keys, raw, pers, features = load_dataset(p)
    prof = get_profile(a.profile)
    tr, va = (keys["split"] == "train").to_numpy(), (keys["split"] == "val").to_numpy()
    if tr.sum() < 100:
        fail(f"only {int(tr.sum())} training days; the data is too short for a train/test split.")

    scaler = RawScaler(features, prof.kind_of).fit(raw[tr])
    Xs = {"raw": scaler.transform(raw), "personal": pers}
    json.dump(scaler.to_dict(), open(p["scaler"], "w"))
    y = keys["in_window"].to_numpy()
    out = keys[["org_id", "user_id", "date", "split", "is_insider", "in_window", "phase3", "rule_score"]].copy()
    summary = {"seed": a.seed, "train_rows": int(tr.sum()), "val_rows": int(va.sum()), "models": {}}
    cfg = AEConfig(epochs=a.epochs, seed=a.seed)

    for rep, X in Xs.items():
        print(f"\n=== input: {rep} ({X.shape[1]} columns) ===")
        t0 = time.time()
        ae = Autoencoder(X.shape[1], cfg)
        h = ae.fit(X[tr], X[va] if va.any() else None, verbose=True)
        ae.save(os.path.join(p["models"], f"ae_{rep}.pt"))
        out[f"ae_{rep}"] = ae.score(X)
        summary["models"][f"ae_{rep}"] = {"epochs_run": h["epochs_run"], "best_epoch": h["best_epoch"],
                                          "stopped_early": h["stopped_early"], "final_train_loss": h["train"][-1],
                                          "best_val_loss": min(h["val"]) if h["val"] else None, "history": h,
                                          "seconds": round(time.time() - t0, 1)}
        end = "stopped early" if h["stopped_early"] else "ran to the epoch limit"
        print(f"  autoencoder: {h['epochs_run']} epochs ({end}), best epoch {(h['best_epoch'] or 0) + 1}, {time.time() - t0:.0f} s")

        t0 = time.time()
        iforest = fit_isolation_forest(X[tr], seed=a.seed)
        import joblib
        joblib.dump(iforest, os.path.join(p["models"], f"if_{rep}.joblib"))
        out[f"if_{rep}"] = isolation_scores(iforest, X)
        summary["models"][f"if_{rep}"] = {"seconds": round(time.time() - t0, 1)}
        print(f"  isolation forest: {time.time() - t0:.0f} s")

        if a.no_xgboost:
            continue
        try:
            t0 = time.time()
            xgb, info = fit_xgboost(X[tr], y[tr], seed=a.seed)
            xgb.save_model(os.path.join(p["models"], f"xgb_{rep}.json"))
            out[f"xgb_{rep}"] = xgboost_scores(xgb, X)
            summary["models"][f"xgb_{rep}"] = {**info, "seconds": round(time.time() - t0, 1)}
            print(f"  xgboost: {info['train_positives']} malicious training days, 300 trees")
        except ValueError as e:
            print(f"  xgboost SKIPPED: {e}")
            summary["models"][f"xgb_{rep}"] = {"skipped": str(e)}

    out.to_csv(p["scores"], index=False, compression="gzip")
    json.dump(summary, open(p["training"], "w"), indent=2, default=float)
    print(f"\nWrote {p['scores']}\nNext: python scripts/phase4/step3_evaluate.py" + (" --profile workspace" if a.profile == "workspace" else ""))


if __name__ == "__main__":
    main()
