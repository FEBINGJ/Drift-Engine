"""Step 2 - local-only vs federated vs centralised, on the SAME test days. Writes outputs/phase5/.

    python scripts/phase5/step2_compare.py

Regimes (all the same autoencoder on the same personal-deviation input; only where the weights were trained differs):
  Local-only            each organisation alone
  Federated             one model, trained by Flower FedAvg, no raw data shared
  Federated + local     the federated model fine-tuned by each organisation
  Centralised           Phase 4's autoencoder, trained on everybody's data pooled (the reference)
Two views: "equal budget" (each organisation's top x% of test days alerts) and "deployable" (each organisation's threshold
was set from its own validation days before the test period).
"""
import argparse
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import KEYS, fail, load_json, need, paths, phase4_fingerprint, phase4_inputs  # noqa: E402
from engine.evaluation.metrics import roc_auc  # noqa: E402
from engine.federated.compare import org_percentile, summarise  # noqa: E402

REGIMES = {"Local-only": "local", "Federated": "federated", "Federated + local fine-tuning": "finetuned",
           "Centralised (Phase 4)": "central"}
COLORS = {"Local-only": "#e08a1e", "Federated": "#1f6f8b", "Federated + local fine-tuning": "#6a4c93",
          "Centralised (Phase 4)": "#7a7a7a"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    p = paths(ap.parse_args().root)
    need(p, "scores", "thresholds", "summary", "rounds", hint="Run step1_federated_train.py first.")
    os.makedirs(p["out"], exist_ok=True)
    sc = pd.read_csv(p["scores"], dtype={"user_id": str, "org_id": str})
    keys, _, _ = phase4_inputs(p)
    if len(sc) != len(keys) or not (sc[KEYS].to_numpy() == keys[KEYS].to_numpy()).all() or \
            not (sc["split"].to_numpy() == keys["split"].to_numpy()).all():
        fail("federated_scores.csv.gz does not match Phase 4's dataset. Run step1_federated_train.py again.")
    thr = load_json(p["thresholds"])
    summ = load_json(p["summary"])
    if summ.get("phase4_fingerprint") != phase4_fingerprint(p):
        fail("Phase 4's results changed after Phase 5 step 1 ran (or step 1 is from an older version). Run step1_federated_train.py again.")
    test = sc[sc["split"] == "test"].copy()
    if test["in_window"].sum() == 0:
        fail("no malicious day in the test period; nothing to measure. Re-run Phase 4 step 1 with a smaller --test-frac.")
    names = {n: c for n, c in REGIMES.items() if c in test.columns and test[c].notna().all()}
    tr = {n: thr[c] for n, c in names.items()}
    tab = summarise(test, names, tr)
    tab.to_csv(os.path.join(p["out"], "regime_comparison.csv"), index=False)
    print(f"Phase 4 input: personal deviations, transform '{summ.get('personal_transform', 'unknown')}'; "
          f"federated validation error {summ.get('validation_error_first_round', float('nan')):.5f} -> "
          f"{summ.get('validation_error_best', float('nan')):.5f}")
    n_ins = int(tab["insiders"].iloc[0])
    print(f"Test period from {summ['cutoff']}: {len(test):,} user-days, {test['org_id'].nunique()} organisations, "
          f"{n_ins} insiders with malicious days, {int(test['in_window'].sum())} malicious days.\n")

    fa = "false_alert_days_per_normal_user_per_30_active_days"
    for view in ("equal budget 2.0%", "equal budget 0.5%", "deployable (threshold from own validation days)"):
        t = tab[tab["view"] == view]
        print(f"View: {view}")
        print(f"  {'regime':32} {'day AUC':>8} {'day AP':>7} {'caught':>8} {'delay':>7} {'false alert days/user/30d':>26} {'alert rate':>11}")
        for r in t.itertuples():
            print(f"  {r.regime:32} {r.day_auc:8.3f} {r.day_ap:7.3f} {int(r.detected):>4}/{int(r.insiders):<3} "
                  f"{r.median_delay_days:>5.1f} d {getattr(r, fa):>26.2f} {r.alert_rate:>10.1%}")
        print()

    spread = float(tab[tab["view"] == "equal budget 2.0%"]["day_auc"].max() - tab[tab["view"] == "equal budget 2.0%"]["day_auc"].min())
    if spread < 0.003:
        print(f"NOTE: the four regimes' day AUC differ by only {spread:.4f}. That is what happens when the models barely learned "
              "(see step 1), not evidence that federated equals centralised. Do not report this table before checking step 1.\n")

    # per-organisation day AUC (does each organisation gain from the federation?)
    rows = []
    for o in sorted(test["org_id"].unique()):
        d = test[test["org_id"] == o]
        row = {"organisation": o, "test_days": len(d), "malicious_days": int(d["in_window"].sum()),
               "insiders": int(d.loc[d["in_window"] == 1, "user_id"].nunique())}
        for n, c in names.items():
            row[n] = roc_auc(d[c], d["in_window"]) if row["malicious_days"] else np.nan
        rows.append(row)
    per = pd.DataFrame(rows)
    per.to_csv(os.path.join(p["out"], "per_organisation_auc.csv"), index=False)
    print("Day AUC per organisation (blank = this organisation has no malicious day in the test period):")
    print(per.to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    print("\nReading guide: with only a handful of insiders per organisation, one more or fewer caught is noise. Compare day AUC "
          "and the false-alert column. The organisations here are slices of one company, so federated and centralised "
          "are expected to be close; local-only is expected to lag when an organisation has little data.")

    # ---- charts
    h = pd.read_csv(p["rounds"])
    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    ax.plot(h["round"], h["train_loss"], color="#1f6f8b", label="training error (average of organisations)")
    ax.plot(h["round"], h["eval_loss"], color="#d6453d", label="validation error (average of organisations)")
    ax.axvline(summ["best_round"], color="#888", ls=":", lw=1)
    ax.set_xlabel("federated round"); ax.set_ylabel("reconstruction error (MSE)")
    ax.set_title("Federated training"); ax.legend(frameon=False, fontsize=8)
    fig.tight_layout(); fig.savefig(os.path.join(p["out"], "1_federated_rounds.png"), dpi=130); plt.close(fig)

    t = tab[tab["view"] == "equal budget 2.0%"]
    fig, axs = plt.subplots(1, 2, figsize=(9.6, 4))
    for ax, col, ttl in ((axs[0], "day_auc", "Day AUC (higher is better)"), (axs[1], fa, "False alert days per normal user per 30 days (lower)")):
        ax.bar(range(len(t)), t[col], color=[COLORS[r] for r in t["regime"]])
        ax.set_xticks(range(len(t))); ax.set_xticklabels([r.replace(" + ", "\n+ ").replace(" (", "\n(") for r in t["regime"]], fontsize=7)
        ax.set_title(ttl, fontsize=9)
    fig.tight_layout(); fig.savefig(os.path.join(p["out"], "2_regime_comparison.png"), dpi=130); plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.2, 4))
    pc = per.set_index("organisation")[list(names)].dropna(how="all")
    if len(pc):
        w = 0.8 / len(names)
        for i, n in enumerate(names):
            ax.bar(np.arange(len(pc)) + i * w, pc[n], w, color=COLORS[n], label=n)
        ax.set_xticks(np.arange(len(pc)) + 0.4 - w / 2); ax.set_xticklabels(pc.index)
        ax.set_ylabel("day AUC"); ax.set_ylim(max(0.0, np.nanmin(pc.to_numpy()) - 0.1), 1.0)
        ax.legend(frameon=False, fontsize=7); ax.set_title("Per organisation")
    fig.tight_layout(); fig.savefig(os.path.join(p["out"], "3_per_organisation.png"), dpi=130); plt.close(fig)

    comm = pd.read_csv(p["comm"])
    per_org = comm.groupby(["organisation", "direction"])["bytes"].sum().unstack().div(1e6).round(2)
    print("\nData exchanged per organisation (MB), whole training:")
    print(per_org.to_string())
    print(f"\nWrote {p['out']}: regime_comparison.csv, per_organisation_auc.csv, 1_federated_rounds.png, "
          f"2_regime_comparison.png, 3_per_organisation.png\nNext: python scripts/phase5/step3_phase5_check.py")


if __name__ == "__main__":
    main()
