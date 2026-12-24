"""Step 2 - how well does it catch insiders? Compares four detectors at the same alert budget. Writes outputs/phase3/.

    python scripts/phase3/step2_evaluate.py

Detectors compared (all on exactly the same user-days):
  Fixed rules                   one global limit per feature for everyone (what most tools do)
  Spike only                    today vs the user's own 30-day baseline, with the peer check
  Spike + drift, no peer check  adds the slow-drift signal, without the peer check
  Spike + drift + peer check    the full Layer 1 engine
"alert budget" = the share of user-days allowed to raise an alert (1% = the top 1% most unusual days).
Labels are used here, and only here, to measure the result.
"""
import argparse
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import KEYS, fail, load_inputs, paths  # noqa: E402
from engine.drift.rules import fit_limits, rule_scores  # noqa: E402
from engine.evaluation.metrics import average_precision, evaluate_detector, roc_auc, roc_curve  # noqa: E402

DETECTORS = {
    "Fixed rules": "rule_score",
    "Spike only": "spike_raw",
    "Spike + drift, no peer check": "score_raw_np",
    "Spike + drift + peer check": "score_raw",
}
COLORS = {"Fixed rules": "#888888", "Spike only": "#e08a1e", "Spike + drift, no peer check": "#8a5cd0",
          "Spike + drift + peer check": "#d6453d"}
BUDGETS = [0.002, 0.005, 0.01, 0.02, 0.05, 0.10]
HEADLINE = 0.02


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--headline-budget", type=float, default=HEADLINE)
    a = ap.parse_args()
    p = paths(a.root)
    feats, labels, scores = load_inputs(p)
    os.makedirs(p["out"], exist_ok=True)

    rules = rule_scores(feats, fit_limits(feats))
    df = scores.merge(labels, on=KEYS, how="left").merge(rules, on=KEYS, how="left")
    df = df[df["scored"] == 1].copy()
    if df.empty:
        fail("no scored days. The data is shorter than the warm-up; rerun step 1 with a smaller --min-short.")

    w = labels[labels["in_window"] == 1].groupby("user_id")["date"].min().rename("window_start").reset_index()
    have_days = df[df["in_window"] == 1]["user_id"].unique()
    windows = w[w["user_id"].isin(have_days)].reset_index(drop=True)
    n_ins_all = int(labels.loc[labels["is_insider"] == 1, "user_id"].nunique())
    print(f"Scored user-days compared: {len(df):,}   insiders with scored window days: {len(windows)} of {n_ins_all}\n")
    if windows.empty:
        fail("no insider has scored days inside their window; nothing to evaluate.")

    # ------------------------------------------------ metrics table
    rows, per = [], {}
    for name, col in DETECTORS.items():
        per[name] = {"day_auc": roc_auc(df[col], df["in_window"]), "day_ap": average_precision(df[col], df["in_window"])}
        for b in BUDGETS:
            r = evaluate_detector(df, col, b, windows, floor=1.0 if col == "rule_score" else None)
            rows.append({"detector": name, **{k: v for k, v in r.items() if k != "delays"}, "delays": json.dumps(r["delays"])})
    tab = pd.DataFrame(rows)
    tab.to_csv(os.path.join(p["out"], "detector_comparison.csv"), index=False)

    head = tab[np.isclose(tab["budget"], a.headline_budget)]
    print(f"At an alert budget of {a.headline_budget:.0%} of user-days:")
    print(f"{'detector':32} {'day AUC':>8} {'insiders caught':>16} {'median delay':>13} {'false alert days/normal user/30d':>34}")
    for r in head.itertuples():
        print(f"{r.detector:32} {per[r.detector]['day_auc']:8.3f} {int(r.detected):>7}/{int(r.insiders):<8} "
              f"{r.median_delay_days:>10.1f} d {r._asdict()['false_alert_days_per_normal_user_per_30_active_days']:>30.2f}")

    # ------------------------------------------------ chart 1: ROC
    fig, ax = plt.subplots(figsize=(6, 5.5))
    for name, col in DETECTORS.items():
        fpr, tpr = roc_curve(df[col].to_numpy(), df["in_window"].to_numpy())
        ax.plot(fpr, tpr, color=COLORS[name], lw=2 if "peer check" in name and "no" not in name else 1.4,
                label=f"{name} (AUC {per[name]['day_auc']:.2f})")
    ax.plot([0, 1], [0, 1], color="#bbb", ls="--", lw=1)
    ax.set_xlabel("false positive rate (normal days alerted)")
    ax.set_ylabel("true positive rate (insider-window days alerted)")
    ax.set_title("Day level: ranking insider-window days")
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    fig.tight_layout()
    fig.savefig(os.path.join(p["out"], "1_roc.png"), dpi=130)
    plt.close(fig)

    # ------------------------------------------------ chart 2: operating curve
    fig, ax = plt.subplots(figsize=(7, 5))
    fa = "false_alert_days_per_normal_user_per_30_active_days"
    for name in DETECTORS:
        t = tab[tab["detector"] == name].sort_values("budget")
        ax.plot(t[fa], t["detection_rate"] * 100, marker="o", ms=4, color=COLORS[name], label=name)
    ax.set_xlabel("false alert days per normal user per 30 active days")
    ax.set_ylabel("% of insiders caught")
    ax.set_ylim(0, 105)
    ax.set_title("Catch rate against alert fatigue (dots = alert budgets 0.2% to 10%)")
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    fig.tight_layout()
    fig.savefig(os.path.join(p["out"], "2_operating_curve.png"), dpi=130)
    plt.close(fig)

    # ------------------------------------------------ chart 3: how fast
    fig, ax = plt.subplots(figsize=(7, 4.5))
    xs = np.arange(0, 31)
    for r in head.itertuples():
        dl = np.array(json.loads(r.delays))
        ax.plot(xs, [100 * (dl <= x).sum() / max(len(windows), 1) for x in xs], color=COLORS[r.detector], label=r.detector, lw=1.8)
    ax.set_xlabel("days after the insider's window starts")
    ax.set_ylabel("% of insiders already alerted")
    ax.set_title(f"Detection delay at a {a.headline_budget:.0%} alert budget")
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    fig.tight_layout()
    fig.savefig(os.path.join(p["out"], "3_detection_delay.png"), dpi=130)
    plt.close(fig)

    # ------------------------------------------------ insider detail + chart 4
    thr = head[head["detector"] == "Spike + drift + peer check"]["threshold"].iloc[0]
    det = []
    for u in windows["user_id"]:
        g = df[df["user_id"] == u].sort_values("date")
        win = g[g["in_window"] == 1]
        alert = win[win["score_raw"] >= thr]
        peak = win.sort_values("risk", ascending=False).iloc[0]
        try:
            fx = json.loads(peak["top_factors"])
            factor = ", ".join(f"{x['feature']} ({x['value']} vs {x['baseline']})" for x in fx)
        except Exception:
            factor = ""
        start = windows.loc[windows["user_id"] == u, "window_start"].iloc[0]
        det.append({"user_id": u, "org_id": g["org_id"].iloc[0], "window_start": start,
                    "peak_risk_in_window": round(float(peak["risk"]), 1),
                    "detected": int(len(alert) > 0),
                    "delay_days": int((pd.to_datetime(alert["date"].min()) - pd.to_datetime(start)).days) if len(alert) else None,
                    "main_signal": peak["signal"], "peak_day_factors": factor})
    dd = pd.DataFrame(det).sort_values("peak_risk_in_window", ascending=False)
    dd.to_csv(os.path.join(p["out"], "insider_detail.csv"), index=False)

    pick = dd.head(4)["user_id"].tolist()
    fig, axes = plt.subplots(2, 2, figsize=(11, 6.5), sharey=True)
    for ax, u in zip(axes.ravel(), pick):
        g = df[df["user_id"] == u].sort_values("date")
        x = pd.to_datetime(g["date"])
        ax.plot(x, g["risk"], color="#2f6fdb", lw=1)
        wnd = g[g["in_window"] == 1]
        if len(wnd):
            ax.axvspan(pd.to_datetime(wnd["date"].min()), pd.to_datetime(wnd["date"].max()), color="#d6453d", alpha=0.18)
        ax.axhline(99, color="#999", ls="--", lw=0.8)
        ax.set_title(f"{u}: risk over time (red = insider window)", fontsize=9)
        ax.set_ylim(0, 102)
        loc = mdates.AutoDateLocator(minticks=3, maxticks=5)
        ax.xaxis.set_major_locator(loc)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(loc))
    for ax in axes.ravel()[len(pick):]:
        ax.axis("off")
    fig.tight_layout()
    fig.savefig(os.path.join(p["out"], "4_example_insiders.png"), dpi=130)
    plt.close(fig)

    # ------------------------------------------------ files
    summary = {"scored_days": int(len(df)), "insiders_evaluated": int(len(windows)), "insiders_total": n_ins_all,
               "headline_budget": a.headline_budget, "day_level": per,
               "headline": {r.detector: {"detected": int(r.detected), "median_delay_days": None if np.isnan(r.median_delay_days) else r.median_delay_days,
                                         "false_alerts_per_30_days": getattr(r, "false_alert_days_per_normal_user_per_30_active_days")}
                            for r in head.itertuples()}}
    with open(os.path.join(p["out"], "eval_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)
    full = head[head["detector"] == "Spike + drift + peer check"].iloc[0]
    rules_ = head[head["detector"] == "Fixed rules"].iloc[0]
    lines = ["# Phase 3 evaluation", "",
             f"- Compared on {len(df):,} scored user-days; {len(windows)} of {n_ins_all} insiders have scored days inside their window.",
             f"- Alert budget {a.headline_budget:.0%} of user-days. Full engine catches {int(full['detected'])}/{int(full['insiders'])} insiders "
             f"(median delay {full['median_delay_days']} days); fixed rules catch {int(rules_['detected'])}/{int(rules_['insiders'])}.",
             "- Day-level AUC: " + ", ".join(f"{k} {v['day_auc']:.3f}" for k, v in per.items()),
             "", "Charts: 1_roc.png, 2_operating_curve.png, 3_detection_delay.png, 4_example_insiders.png",
             "Tables: detector_comparison.csv (every detector at every budget), insider_detail.csv (one row per insider)"]
    with open(os.path.join(p["out"], "eval_report.md"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\nWrote files to {p['out']}")


if __name__ == "__main__":
    main()
