"""Step 4 - score every user-day with the Phase 3 engine (workspace profile) and see which attacks it catches.

    python scripts/phase3_5/step4_score_and_evaluate.py

Writes data/processed/workspace_sim/user_day_scores.csv.gz and outputs/phase3_5/ (tables, report, charts).
The same scoring code as Phase 3 runs here; only the feature profile is different. Labels are used only to measure.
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

from _common import KEYS, fail, need, paths  # noqa: E402
from engine.baseline.profile import DriftConfig  # noqa: E402
from engine.drift.rules import fit_limits, rule_scores  # noqa: E402
from engine.drift.scoring import score_users  # noqa: E402
from engine.evaluation.metrics import alert_threshold, evaluate_detector  # noqa: E402

DETECTORS = {"Fixed rules": "rule_score", "Spike + drift, no peer check": "score_raw_np",
             "Spike + drift + peer check": "score_raw"}
BUDGETS = [0.005, 0.01, 0.02, 0.05]
# the factor family an admin should be pointed to for each injected attack (any of these counts as a correct explanation)
EXPECTED = {
    "night_mass_download": {"Drive downloads"},
    "new_country_takeover": {"Network locations", "Drive viewing", "New documents", "Sign-ins"},
    "external_share_burst": {"Drive sharing"},
    "rogue_oauth_app": {"Third-party apps"},
    "failed_logon_burst": {"Sign-ins", "Google risk signals"},
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--budget", type=float, default=0.02, help="share of user-days allowed to alert (headline)")
    a = ap.parse_args()
    p = paths(a.root)
    need(p, "features", "labels", "users", "truth_days", hint="Run steps 1 to 3 first.")
    os.makedirs(p["out"], exist_ok=True)

    feats = pd.read_csv(p["features"], dtype={"user_id": str, "group": str}).fillna({"group": ""})
    labels = pd.read_csv(p["labels"], dtype={"user_id": str})
    tdays = pd.read_csv(p["truth_days"], dtype={"user_id": str})
    users = pd.read_csv(p["users"], dtype={"user_id": str}).fillna("")

    scores = score_users(feats, DriftConfig(), profile="workspace")
    scores.to_csv(p["scores"], index=False, compression="gzip")
    rules = rule_scores(feats, fit_limits(feats, profile="workspace"))
    df = (scores.merge(labels, on=KEYS, how="left").merge(rules, on=KEYS, how="left")
          .merge(feats[KEYS + ["group"]], on=KEYS, how="left"))
    df = df[df["scored"] == 1].copy()
    if df.empty:
        fail("no scored days; the data is shorter than the warm-up.")
    df = df.merge(tdays.rename(columns={"scenario": "attack"}), left_on=["user_id", "date"], right_on=["user_id", "date"], how="left")
    df["attack_day"] = df["attack"].notna().astype(int)

    w = labels[labels["in_window"] == 1].groupby("user_id")["date"].min().rename("window_start").reset_index()
    windows = w[w["user_id"].isin(df[df["in_window"] == 1]["user_id"].unique())].reset_index(drop=True)
    n_ins = int(users["is_insider"].astype(str).str.lower().eq("true").sum())
    print(f"Scored user-days: {len(df):,}   attacked accounts with scored days in their window: {len(windows)} of {n_ins}\n")
    if windows.empty:
        fail("no attacked account has scored days in its window.")

    rows = []
    for name, col in DETECTORS.items():
        for b in BUDGETS:
            r = evaluate_detector(df, col, b, windows, floor=1.0 if col == "rule_score" else None)
            rows.append({"detector": name, **{k: v for k, v in r.items() if k != "delays"}})
    tab = pd.DataFrame(rows)
    tab.to_csv(os.path.join(p["out"], "detector_comparison.csv"), index=False)
    fa = "false_alert_days_per_normal_user_per_30_active_days"
    head = tab[np.isclose(tab["budget"], a.budget)]
    print(f"Alert budget {a.budget:.0%} of user-days:")
    print(f"{'detector':32} {'attacked accounts caught':>25} {'median delay':>13} {'false alert days/normal user/30d':>34}")
    for r in head.itertuples():
        print(f"{r.detector:32} {int(r.detected):>16}/{int(r.insiders):<8} {r.median_delay_days:>10.1f} d {getattr(r, fa):>30.2f}")

    # ---------------------------------------------------------- per scenario (on the real attack days)
    thr = float(head[head["detector"] == "Spike + drift + peer check"]["threshold"].iloc[0])
    thr_rules = float(head[head["detector"] == "Fixed rules"]["threshold"].iloc[0])
    att = df[df["attack_day"] == 1]
    srows = []
    for sc, g in att.groupby("attack"):
        per_user = g.groupby("user_id")
        caught = int((per_user["score_raw"].max() >= thr).sum())
        caught_r = int(((per_user["rule_score"].max() >= thr_rules) & (per_user["rule_score"].max() > 1.0)).sum())
        peak = g.sort_values("risk", ascending=False).drop_duplicates("user_id")
        right, shown = 0, []
        for t in peak["top_factors"]:
            try:
                fams = [x["group"] for x in json.loads(t)]
            except Exception:
                fams = []
            shown.append(fams)
            right += int(bool(set(fams) & EXPECTED.get(sc, set())))
        srows.append({"scenario": sc, "accounts": int(per_user.ngroups), "caught_by_engine": caught,
                      "caught_by_fixed_rules": caught_r, "median_peak_risk": round(float(peak["risk"].median()), 1),
                      "right_family_in_top3": right, "example_top3": " | ".join(shown[0]) if shown and shown[0] else ""})
    st = pd.DataFrame(srows).sort_values("scenario")
    st.to_csv(os.path.join(p["out"], "scenario_detection.csv"), index=False)
    print(f"\nBy attack type (an account counts as caught if any real attack day scores above the {a.budget:.0%} threshold):")
    print(st.to_string(index=False))

    # ---------------------------------------------------------- the audit week (population-wide shift)
    meta = json.load(open(p["meta"]))
    ad_days = set(meta.get("audit_week_days") or [])
    audit = {}
    if ad_days:
        thr_np = alert_threshold(df["score_raw_np"].to_numpy(), a.budget)
        thr_p = alert_threshold(df["score_raw"].to_numpy(), a.budget)
        fin = df[(df["group"] == meta["audit_week_department"]) & df["date"].isin(ad_days) & (df["is_insider"] == 0)]
        audit = {"days_checked": int(len(fin)), "alert_share_without_peer_check": float((fin["score_raw_np"] >= thr_np).mean()),
                 "alert_share_with_peer_check": float((fin["score_raw"] >= thr_p).mean())}
        print(f"\nAudit week ({meta['audit_week_department']}: everyone downloads more, harmless), {audit['days_checked']} normal user-days:")
        print(f"  alerted without the peer check: {audit['alert_share_without_peer_check']:.0%}   "
              f"with the peer check: {audit['alert_share_with_peer_check']:.0%}")

    # ---------------------------------------------------------- charts
    ex = []
    for sc in sorted(att["attack"].unique()):
        g = att[att["attack"] == sc].sort_values("risk", ascending=False)
        ex.append((sc, g["user_id"].iloc[0]))
    fig, axes = plt.subplots(2, 3, figsize=(13, 6.5))
    for ax, (sc, u) in zip(axes.ravel(), ex):
        g = df[df["user_id"] == u].sort_values("date")
        ax.plot(pd.to_datetime(g["date"]), g["risk"], color="#2f6fdb", lw=1)
        m = g[g["attack_day"] == 1]
        ax.scatter(pd.to_datetime(m["date"]), m["risk"], color="#d6453d", s=26, zorder=3)
        ax.axhline(99, color="#999", ls="--", lw=0.8)
        ax.set_title(f"{sc.replace('_', ' ')}", fontsize=9)
        ax.set_ylim(0, 103)
        loc = mdates.AutoDateLocator(minticks=3, maxticks=5)
        ax.xaxis.set_major_locator(loc)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(loc))
    ax = axes.ravel()[len(ex)] if len(ex) < 6 else None
    if ax is not None and ad_days:
        f = df[df["group"] == meta["audit_week_department"]]
        thr_np = alert_threshold(df["score_raw_np"].to_numpy(), a.budget)
        thr_p = alert_threshold(df["score_raw"].to_numpy(), a.budget)
        size = f["user_id"].nunique()  # share of the WHOLE department, so quiet days with few active users do not jump to 100%
        daily = f.groupby("date").agg(np_=("score_raw_np", lambda s: (s >= thr_np).sum() / size),
                                      p_=("score_raw", lambda s: (s >= thr_p).sum() / size)).reset_index()
        x = pd.to_datetime(daily["date"])
        ax.plot(x, daily["np_"] * 100, color="#8a5cd0", lw=1.2, label="no peer check")
        ax.plot(x, daily["p_"] * 100, color="#d6453d", lw=1.2, label="with peer check")
        ax.axvspan(pd.to_datetime(min(ad_days)), pd.to_datetime(max(ad_days)), color="#999", alpha=0.2)
        ax.set_title(f"{meta['audit_week_department']}: % of department alerted (grey = audit week)", fontsize=9)
        ax.legend(frameon=False, fontsize=8)
        loc = mdates.AutoDateLocator(minticks=3, maxticks=5)
        ax.xaxis.set_major_locator(loc)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(loc))
    for ax in axes.ravel()[len(ex) + (1 if ad_days else 0):]:
        ax.axis("off")
    fig.suptitle("Risk over time: one attacked account per attack type (red = real attack days)", fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(p["out"], "workspace_examples.png"), dpi=130)
    plt.close(fig)

    summary = {"scored_days": int(len(df)), "attacked_accounts": int(len(windows)), "budget": a.budget, "threshold": thr,
               "headline": {r.detector: {"detected": int(r.detected), "of": int(r.insiders),
                                         "median_delay_days": None if np.isnan(r.median_delay_days) else r.median_delay_days,
                                         "false_alerts_per_normal_user_30d": getattr(r, fa)} for r in head.itertuples()},
               "scenarios": st.to_dict(orient="records"), "audit_week": audit}
    json.dump(summary, open(os.path.join(p["out"], "workspace_eval_summary.json"), "w"), indent=1)
    full = head[head["detector"] == "Spike + drift + peer check"].iloc[0]
    rl = head[head["detector"] == "Fixed rules"].iloc[0]
    lines = ["# Phase 3.5: Workspace simulation results", "",
             f"- {len(df):,} scored user-days, {len(windows)} attacked accounts. Alert budget {a.budget:.0%}.",
             f"- Engine caught {int(full['detected'])}/{int(full['insiders'])} (median delay {full['median_delay_days']} days); "
             f"fixed rules {int(rl['detected'])}/{int(rl['insiders'])}.",
             "- These are simulated attacks with known size. They show the pipeline works on Workspace-shaped data; "
             "they are NOT a measure of real-world accuracy (that comes from CERT in Phase 9).", "",
             "Files: detector_comparison.csv, scenario_detection.csv, workspace_eval_summary.json, workspace_examples.png"]
    open(os.path.join(p["out"], "workspace_report.md"), "w").write("\n".join(lines) + "\n")
    print(f"\nWrote files to {p['out']}\nNext: python scripts/phase3_5/step5_phase3_5_check.py")


if __name__ == "__main__":
    main()
