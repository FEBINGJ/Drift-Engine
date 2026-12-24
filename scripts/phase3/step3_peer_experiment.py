"""Step 3 - the "exam week" experiment: why the peer check matters.

    python scripts/phase3/step3_peer_experiment.py

We take the real feature table and, for one peer group, push several behaviours up for 7 days for EVERYONE in the group
at once (more web, more file copying, more e-mail: what a deadline or exam week looks like). Then we score it twice:
without the peer check, and with it. The alert limit is fixed beforehand from the untouched data (top 5% of days),
so we can count how many of the shifted days would raise an alert.

Expected: without the peer check the group's alert rate jumps far above 5% (a false alarm storm); with it, it stays near 5%.
Labels are not used here.
"""
import argparse
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import fail, paths  # noqa: E402
from engine.baseline.profile import DriftConfig  # noqa: E402
from engine.drift.scoring import score_users  # noqa: E402

SHIFT_FEATURES = ["web_count", "web_unique_domains", "file_copy_count", "email_count", "total_events", "offhours_web"]
BUDGET = 0.05


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--strength", type=float, default=3.0, help="size of the shift, in standard deviations of each feature")
    a = ap.parse_args()
    p = paths(a.root)
    if not os.path.isfile(p["features"]):
        fail("feature file not found. Finish Phase 2 first.")
    feats = pd.read_csv(p["features"], dtype={"group": str})
    feats["group"] = feats["group"].fillna("")
    cfg = DriftConfig()

    base = score_users(feats, cfg)
    scored0 = base[base["scored"] == 1]
    lim = {"No peer check": float(np.nanquantile(scored0["score_raw_np"], 1 - BUDGET)),
           "With peer check": float(np.nanquantile(scored0["score_raw"], 1 - BUDGET))}
    col = {"No peer check": "score_raw_np", "With peer check": "score_raw"}

    users = feats.groupby(["org_id", "group"])["user_id"].nunique().sort_values(ascending=False)
    (org, grp), size = users.index[0], int(users.iloc[0])
    if size >= 10:
        members = feats.loc[(feats["org_id"] == org) & (feats["group"] == grp), "user_id"].unique()
        who = f"peer group '{grp}' in {org} ({size} users)"
    else:  # groups too small to be peers: shift a whole organisation
        org = feats.groupby("org_id")["user_id"].nunique().idxmax()
        members = feats.loc[feats["org_id"] == org, "user_id"].unique()
        who = f"the whole organisation {org} ({len(members)} users; peer groups are too small here)"
    dates = sorted(feats["date"].unique())
    start = dates[int(0.65 * len(dates))]
    week = [d for d in dates if start <= d <= str((pd.to_datetime(start) + pd.Timedelta(days=a.days - 1)).date())]

    mod = feats.copy()
    mod[SHIFT_FEATURES] = mod[SHIFT_FEATURES].astype(float)
    cells = mod["user_id"].isin(members) & mod["date"].isin(week) & (mod["active"] == 1)
    act = feats[feats["active"] == 1]
    for f in SHIFT_FEATURES:
        mod.loc[cells, f] = mod.loc[cells, f] + a.strength * max(float(act[f].std()), 1.0)
    after = score_users(mod, cfg)
    print(f"Shifting {len(SHIFT_FEATURES)} behaviours by {a.strength} standard deviations for 7 days "
          f"({week[0]} to {week[-1]}) in {who}.\n")

    key = ["user_id", "date"]
    def cell_mask(s):
        return s["user_id"].isin(members) & s["date"].isin(week) & (s["scored"] == 1)

    out = {"group": who, "days": [week[0], week[-1]], "budget": BUDGET, "strength": a.strength, "rows": {}}
    print(f"{'':18} {'alert rate in those days, untouched data':>42} {'after the shift':>18}")
    for name in lim:
        r0 = float((base.loc[cell_mask(base), col[name]] >= lim[name]).mean())
        r1 = float((after.loc[cell_mask(after), col[name]] >= lim[name]).mean())
        out["rows"][name] = {"untouched": r0, "shifted": r1}
        print(f"{name:18} {r0:>41.1%} {r1:>18.1%}")
    others = after[~after["user_id"].isin(members) & after["date"].isin(week) & (after["scored"] == 1)]
    if len(others):
        out["other_users_with_peer_check"] = float((others["score_raw"] >= lim["With peer check"]).mean())
        print(f"\nUsers outside the shifted group on the same days (with peer check): {out['other_users_with_peer_check']:.1%} alert (expected near {BUDGET:.0%}).")

    os.makedirs(p["out"], exist_ok=True)
    fig, ax = plt.subplots(figsize=(6.5, 4.5))
    x = np.arange(2)
    ax.bar(x - 0.18, [out["rows"][n]["untouched"] * 100 for n in lim], 0.36, label="untouched data", color="#bbbbbb")
    ax.bar(x + 0.18, [out["rows"][n]["shifted"] * 100 for n in lim], 0.36, label="after a group-wide shift", color="#d6453d")
    ax.axhline(BUDGET * 100, color="#333", ls="--", lw=1)
    ax.set_xticks(x)
    ax.set_xticklabels(list(lim))
    ax.set_ylabel("% of the group's days that raise an alert")
    ax.set_title("Exam-week experiment")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(os.path.join(p["out"], "5_peer_experiment.png"), dpi=130)
    plt.close(fig)
    with open(os.path.join(p["out"], "peer_experiment.json"), "w") as f:
        json.dump(out, f, indent=2)
    print(f"\nWrote {os.path.join(p['out'], '5_peer_experiment.png')} and peer_experiment.json")


if __name__ == "__main__":
    main()
