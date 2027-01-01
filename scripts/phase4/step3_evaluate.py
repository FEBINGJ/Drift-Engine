"""Step 3 - how well does each model catch insiders in the FUTURE (the test period)? Writes outputs/phase4/.

    python scripts/phase4/step3_evaluate.py [--profile cert] [--budget 0.02]

Every detector is judged on exactly the same test days. "Alert budget" = the share of test user-days allowed to alert.
Only insiders whose malicious window reaches the test period count; for them the delay is measured from the first
window day INSIDE the test period (an insider already active before the cutoff would otherwise look late).
Labels are used here only to measure.
"""
import argparse
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import DETECTORS, check_aligned, fail, load_dataset, need, paths  # noqa: E402
from engine.evaluation.metrics import alert_threshold, average_precision, evaluate_detector, roc_auc, roc_curve  # noqa: E402
from engine.features.profiles import get_profile  # noqa: E402
from engine.models.autoencoder import Autoencoder  # noqa: E402
from engine.models.explain import top_factors  # noqa: E402
from engine.models.representation import Column, RawScaler  # noqa: E402

BUDGETS = [0.005, 0.01, 0.02, 0.05, 0.10]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--profile", default="cert", choices=["cert", "workspace"])
    ap.add_argument("--budget", type=float, default=0.02)
    a = ap.parse_args()
    p = paths(a.root, a.profile)
    need(p, "scores", hint="Run step2_train.py first.")
    os.makedirs(p["out"], exist_ok=True)
    sc = pd.read_csv(p["scores"], dtype={"user_id": str, "org_id": str})
    split = json.load(open(p["split"]))
    keys, raw, pers, features = load_dataset(p)
    check_aligned(keys, sc, split)
    test = sc[sc["split"] == "test"].copy()
    dets = [(c, n, col) for c, n, col in DETECTORS if c in test.columns and test[c].notna().any()]
    w = test[test["in_window"] == 1].groupby("user_id")["date"].min().rename("window_start").reset_index()
    if w.empty:
        fail("no insider has malicious-window days in the test period; nothing to measure. Rerun step 1 with a smaller --test-frac.")
    print(f"Test period {split['cutoff']} to {test['date'].max()}: {len(test):,} user-days, "
          f"{test['user_id'].nunique()} users, {len(w)} insiders with window days, "
          f"{int(test['in_window'].sum())} malicious days.")
    print(f"Personal-deviation input shown to the models: {split.get('personal_transform', 'sqrt')} "
          f"(sqrt is the default; 'none' is the comparison run, so never mix the two in one table).\n")

    budgets = sorted(set(BUDGETS) | {a.budget})
    rows, per = [], {}
    for c, name, _ in dets:
        per[c] = {"day_auc": roc_auc(test[c], test["in_window"]), "day_ap": average_precision(test[c], test["in_window"])}
        floor = 1.0 if c == "rule_score" else None
        for b in budgets:
            r = evaluate_detector(test, c, b, w, floor=floor)
            hit = test[c].to_numpy() >= alert_threshold(test[c], b)
            if floor is not None:
                hit &= test[c].to_numpy() > floor
            # real alert rate (ties in a score can push it above the budget) and the share of malicious days alerted
            r["alert_rate"] = float(hit.mean())
            r["window_days_alerted"] = float(hit[test["in_window"].to_numpy() == 1].mean())
            rows.append({"detector": c, "label": name, **{k: v for k, v in r.items() if k != "delays"}})
    tab = pd.DataFrame(rows)
    tab.to_csv(os.path.join(p["out"], "model_comparison.csv"), index=False)

    fa = "false_alert_days_per_normal_user_per_30_active_days"
    for b in (a.budget, 0.005):
        h = tab[np.isclose(tab["budget"], b)]
        print(f"At an alert budget of {b:.1%} of test user-days:")
        print(f"{'detector':50} {'day AUC':>8} {'day AP':>7} {'caught':>9} {'malicious days alerted':>23} {'delay':>8} {'false alert days/user/30d':>26} {'real alert rate':>16}")
        over = False
        for r in h.itertuples():
            flag = "*" if r.alert_rate > 1.5 * b else " "
            over |= flag == "*"
            print(f"{r.label:50} {per[r.detector]['day_auc']:8.3f} {per[r.detector]['day_ap']:7.3f} "
                  f"{int(r.detected):>4}/{int(r.insiders):<4} {r.window_days_alerted:>22.0%} {r.median_delay_days:>6.1f} d {getattr(r, fa):>24.2f} "
                  f"{r.alert_rate:>14.1%} {flag}")
        if over:
            print("  * more days alerted than the budget: many days share the same score (typical for XGBoost, which "
                  "gives almost everything one of two values), so the budget cannot be met and the row flatters the catch rate.")
        print()
    if any(c.startswith("xgb") for c, _, _ in dets):
        print("Reading guide: XGBoost was told which days before the test period were malicious (a luxury real deployments "
              "rarely have). Insiders whose window began before the cutoff are insiders it has already seen, so its "
              "numbers do not show how it would do on a NEW insider. Everything else learned from ordinary behaviour only.\n"
              "Delay is counted from the first malicious day inside the test period, not from the true start of the attack.\n")

    # ---- charts
    fig, ax = plt.subplots(figsize=(6.4, 5.6))
    for c, name, col in dets:
        fpr, tpr = roc_curve(test[c].to_numpy(), test["in_window"].to_numpy())
        ax.plot(fpr, tpr, color=col, lw=2 if c == "ae_personal" else 1.3, label=f"{name} ({per[c]['day_auc']:.2f})")
    ax.plot([0, 1], [0, 1], color="#bbb", ls="--", lw=1)
    ax.set_xlabel("false positive rate"); ax.set_ylabel("true positive rate")
    ax.set_title("Test period: ranking insider-window days")
    ax.legend(frameon=False, fontsize=6.5, loc="lower right")
    fig.tight_layout(); fig.savefig(os.path.join(p["out"], "1_roc.png"), dpi=130); plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.2, 5))
    for c, name, col in dets:
        t = tab[tab["detector"] == c].sort_values("budget")
        ax.plot(t[fa], t["detection_rate"] * 100, marker="o", ms=4, color=col, label=name)
    ax.set_xlabel("false alert days per normal user per 30 active days"); ax.set_ylabel("% of insiders caught")
    ax.text(0.01, 0.01, "detectors whose scores tie heavily alert more days than their budget", transform=ax.transAxes, fontsize=6, color="#777")
    ax.set_ylim(0, 105); ax.set_title("Catch rate against alert fatigue (dots = budgets 0.5% to 10%)")
    ax.legend(frameon=False, fontsize=6.5, loc="lower right")
    fig.tight_layout(); fig.savefig(os.path.join(p["out"], "2_operating_curve.png"), dpi=130); plt.close(fig)

    summ = json.load(open(p["training"])) if os.path.isfile(p["training"]) else {"models": {}}
    fig, axs = plt.subplots(1, 2, figsize=(9, 3.6), sharey=False)
    for ax, rep in zip(axs, ("personal", "raw")):
        h = summ["models"].get(f"ae_{rep}", {}).get("history")
        if h:
            ax.plot(h["train"], label="train", color="#1f6f8b")
            if h["val"]:
                ax.plot(h["val"], label="validation", color="#d6453d")
            if h["best_epoch"] is not None:
                ax.axvline(h["best_epoch"], color="#888", ls=":", lw=1)
        ax.set_title(f"Autoencoder, {rep} input"); ax.set_xlabel("epoch"); ax.set_ylabel("reconstruction error (MSE)")
        ax.legend(frameon=False)
    fig.tight_layout(); fig.savefig(os.path.join(p["out"], "3_training_curves.png"), dpi=130); plt.close(fig)

    # ---- explanations for the autoencoder (personal input): each insider's most unusual window day in the test period
    prof = get_profile(a.profile)
    ae_path = os.path.join(p["models"], "ae_personal.pt")
    if os.path.isfile(ae_path):
        ae = Autoencoder.load(ae_path)
        cols = [Column(f"{f}|{s}", f, s, prof.group_of[f]) for s in ("spike", "drift") for f in features]
        idx = []
        for u in w["user_id"]:
            m = (keys["split"] == "test") & (keys["user_id"] == u) & (keys["in_window"] == 1)
            ii = np.where(m.to_numpy())[0]
            idx.append(int(ii[np.argmax(sc.loc[ii, "ae_personal"].to_numpy())]))
        facs = top_factors(pers[idx], ae.reconstruct(pers[idx]), cols, range(len(idx)), direction="above")
        ex = keys.iloc[idx][["org_id", "user_id", "date"]].copy()
        ex["ae_risk_score"] = sc.loc[idx, "ae_personal"].to_numpy()
        ex["top_factors"] = facs
        ex.to_csv(os.path.join(p["out"], "autoencoder_explanations.csv"), index=False)
        print("Why the autoencoder flagged each insider's most unusual day (top families, share of the 'higher than expected' error):")
        for r in ex.head(8).itertuples():
            items = json.loads(r.top_factors)
            txt = "; ".join(f"{i['group']} ({i['share']:.0%}, {i['feature']} {i['signal']})" for i in items) or "(no family above 5%)"
            print(f"  {r.user_id} {r.date}: {txt}")

    json.dump({"split": split, "per_detector": per, "table": tab.to_dict("records")},
              open(os.path.join(p["out"], "model_comparison.json"), "w"), indent=2, default=float)
    print(f"\nWrote {p['out']}: model_comparison.csv/json, 1_roc.png, 2_operating_curve.png, 3_training_curves.png, "
          f"autoencoder_explanations.csv\nNext: python scripts/phase4/step4_phase4_check.py" + (" --profile workspace" if a.profile == "workspace" else ""))


if __name__ == "__main__":
    main()
