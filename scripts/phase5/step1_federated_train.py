"""Step 1 - train the autoencoder three ways on the PAST: local-only, federated (Flower FedAvg), federated + fine-tuned.

    python scripts/phase5/step1_federated_train.py [--rounds 30] [--local-epochs 2] [--finetune-epochs 10] [--seed 7]

Uses Phase 4's personal-deviation input and its time split (train / validation / test), so everything is comparable with
Phase 4's centralised autoencoder. Writes data/processed/federated/.
  local-only   each organisation trains alone on its own training days
  federated    in each round every organisation trains a little on its own days starting from the same global weights,
               sends back only weights, and the server averages them
  fine-tuned   each organisation continues from the federated model on its own days for a few epochs
Raw days never leave an organisation: every message is checked, and logged in communication_log.csv.
"""
import argparse
import json
import os
import time

import numpy as np
import pandas as pd

from _common import KEYS, SEED, fail, load_json, paths, phase4_fingerprint, phase4_inputs
from engine.federated.personalise import fine_tune, validation_threshold
from engine.federated.simulation import run_federated
from engine.models.autoencoder import AEConfig, Autoencoder


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--rounds", type=int, default=30)
    ap.add_argument("--local-epochs", type=int, default=2)
    ap.add_argument("--finetune-epochs", type=int, default=10)
    ap.add_argument("--alert-rate", type=float, default=0.02, help="share of an organisation's validation days above its threshold")
    ap.add_argument("--seed", type=int, default=SEED)
    a = ap.parse_args()
    p = paths(a.root)
    keys, X, central = phase4_inputs(p)
    transform = load_json(p["split"]).get("personal_transform", "sqrt")
    print(f"Phase 4 input: personal deviations, transform '{transform}'")
    if transform != "sqrt":
        print("  WARNING: Phase 4 is currently prepared with the comparison input (--personal-transform none). On that input the "
              "autoencoder barely learns (Phase 4 stops it at epoch 2), so every regime would score alike and tell you nothing. "
              "Restore it first: python scripts/phase4/step1_prepare.py, then step2_train.py, then run this step again.")
    os.makedirs(p["fed"], exist_ok=True)
    cfg = AEConfig(seed=a.seed)

    orgs = sorted(keys["org_id"].unique())
    data, idx = {}, {}
    for o in orgs:
        m = (keys["org_id"] == o).to_numpy()
        tr, va = m & (keys["split"] == "train").to_numpy(), m & (keys["split"] == "val").to_numpy()
        idx[o] = (m, tr, va)
        print(f"{o}: {int(tr.sum()):,} training days, {int(va.sum()):,} validation days, "
              f"{int((m & (keys['split'] == 'test').to_numpy()).sum()):,} test days, "
              f"{keys.loc[m, 'user_id'].nunique()} users")
        if tr.sum() < 100:
            fail(f"{o} has only {int(tr.sum())} training days; federated learning needs a sensible amount per organisation.")
        if va.sum() < 20:
            fail(f"{o} has only {int(va.sum())} validation days. Each organisation needs its own validation days (to pick the "
                 f"best round, stop training early and set its threshold). Re-run Phase 4 step 1 with a larger --val-frac.")
        data[o] = (X[tr], X[va])
    if len(orgs) < 2:
        fail("Phase 4's data has a single organisation. Federated learning needs at least two (cert-a, cert-b, ...). "
             "Re-run Phase 1 with 3 organisations.")

    out = keys[KEYS + ["split", "is_insider", "in_window"]].copy()
    out["central"] = central["ae_personal"].to_numpy()
    summary = {"seed": a.seed, "rounds": a.rounds, "local_epochs": a.local_epochs, "orgs": orgs, "per_org": {}}

    # ---- local-only
    print("\n=== local-only (each organisation alone) ===")
    out["local"] = np.nan
    local_models = {}
    for o in orgs:
        m, tr, va = idx[o]
        t0 = time.time()
        ae = Autoencoder(X.shape[1], cfg)
        h = ae.fit(X[tr], X[va])
        ae.save(os.path.join(p["fed"], f"local_{o}.pt"))
        out.loc[m, "local"] = ae.score(X[m])
        local_models[o] = ae
        summary["per_org"][o] = {"train_days": int(tr.sum()), "val_days": int(va.sum()), "local_epochs_run": h["epochs_run"]}
        print(f"  {o}: {h['epochs_run']} epochs ({time.time() - t0:.0f} s)")

    # ---- federated
    print(f"\n=== federated: {a.rounds} rounds, {a.local_epochs} local epochs per round, Flower FedAvg (organisations train in parallel from the same weights) ===")
    t0 = time.time()
    res = run_federated(data, cfg, rounds=a.rounds, local_epochs=a.local_epochs)
    glob = Autoencoder(X.shape[1], cfg)
    glob.set_parameters(res.best_arrays)
    glob.save(os.path.join(p["fed"], "federated_global.pt"))
    out["federated"] = glob.score(X)
    h = res.history
    print(f"{'round':>6} {'train error':>12} {'validation error':>17}")
    for r in h.itertuples():
        if r.round in (1, 2, 3) or r.round % 5 == 0 or r.round == res.best_round or r.round == a.rounds:
            print(f"{r.round:>6} {r.train_loss:>12.5f} {r.eval_loss:>17.5f}" + ("   <- kept" if r.round == res.best_round else ""))
    print(f"  best round {res.best_round} of {a.rounds} ({time.time() - t0:.0f} s)")
    first, best = float(h["eval_loss"].iloc[0]), float(h["eval_loss"].min())
    flat = (first - best) / first < 0.05
    if flat:
        print("  WARNING: the validation error fell by less than 5% over all rounds, so the federated model hardly learned. "
              "Local-only, federated and centralised will then look the same and the comparison proves nothing. "
              "Check that Phase 4 was prepared with the default input (step 1 prints 'transform ...' above).")
    h.to_csv(p["rounds"], index=False)
    res.comm.to_csv(p["comm"], index=False)
    mb = res.comm.groupby("direction")["bytes"].sum() / 1e6
    print(f"  exchanged: {mb.get('down', 0):.2f} MB down (the global model, sent for training and again for validation), "
          f"{mb.get('up', 0):.2f} MB up (each organisation's trained weights). Every model message is {res.n_params:,} weights "
          f"({res.n_params * 4 / 1e3:.0f} KB); the only other thing sent back is a few numbers.")

    # ---- fine-tuned
    print(f"\n=== federated + local fine-tuning ({a.finetune_epochs} epochs at most) ===")
    out["finetuned"] = np.nan
    ft_models = {}
    for o in orgs:
        m, tr, va = idx[o]
        model, improved = fine_tune(res.best_arrays, X[tr], X[va], cfg, epochs=a.finetune_epochs)
        model.save(os.path.join(p["fed"], f"finetuned_{o}.pt"))
        out.loc[m, "finetuned"] = model.score(X[m])
        ft_models[o] = model
        summary["per_org"][o]["finetune_improved"] = bool(improved)
        print(f"  {o}: {'fine-tuned model has a lower validation error' if improved else 'kept the global model (fine-tuning did not lower the validation error)'}")

    # ---- thresholds fixed from each organisation's own validation days
    thr = {}
    for col in ("local", "federated", "finetuned", "central"):
        thr[col] = {}
        for o in orgs:
            m, tr, va = idx[o]
            thr[col][o] = validation_threshold(out.loc[va, col].to_numpy(), a.alert_rate)
    with open(p["thresholds"], "w") as f:
        json.dump(thr, f, indent=2)

    split4 = load_json(p["split"])
    p4 = load_json(os.path.join(os.path.dirname(p["split"]), "training_summary.json")) \
        if os.path.isfile(os.path.join(os.path.dirname(p["split"]), "training_summary.json")) else {}
    central_epochs = p4.get("models", {}).get("ae_personal", {}).get("epochs_run")
    summary["training_budget_epochs"] = {"local_only": {o: summary["per_org"][o]["local_epochs_run"] for o in orgs},
                                         "federated": a.rounds * a.local_epochs, "centralised_pooled": central_epochs}
    print(f"\nTraining budget (epochs over the organisation's own days / over the pooled days): local-only "
          f"{', '.join(str(summary['per_org'][o]['local_epochs_run']) for o in orgs)}; federated {a.rounds * a.local_epochs} "
          f"(+ up to {a.finetune_epochs} fine-tuning); centralised {central_epochs}. The budgets differ, as each regime stops "
          f"on its own validation days.")
    summary.update({"phase4_fingerprint": phase4_fingerprint(p), "n_params": res.n_params, "best_round": res.best_round,
                    "bytes_down": int(res.comm.loc[res.comm["direction"] == "down", "bytes"].sum()),
                    "bytes_up": int(res.comm.loc[res.comm["direction"] == "up", "bytes"].sum()),
                    "alert_rate": a.alert_rate, "cutoff": split4["cutoff"], "personal_transform": transform,
                    "validation_error_first_round": first, "validation_error_best": best, "flat_training": bool(flat)})
    with open(p["summary"], "w") as f:
        json.dump(summary, f, indent=2)
    out.to_csv(p["scores"], index=False, compression="gzip")
    print(f"\nWrote {p['fed']}\nNext: python scripts/phase5/step2_compare.py")


if __name__ == "__main__":
    main()
