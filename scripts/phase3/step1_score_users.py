"""Step 1 - score every active user-day: personal baseline, drift, peer check, risk 0-100, contributing factors.

    python scripts/phase3/step1_score_users.py [--no-peer] [--short-window 30] [--ref-window 90] ...

Reads data/processed/features/user_day_features.csv.gz (Phase 2). Labels are NOT read: scoring never sees who the
insiders are. Writes data/processed/scores/user_day_scores.csv.gz, scoring_config.json and scoring_summary.json.
"""
import argparse
import json
import os
import time

import numpy as np
import pandas as pd

from _common import fail, paths
from engine.baseline.profile import DriftConfig
from engine.drift.scoring import score_users


def main():
    d = DriftConfig()
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--short-window", type=int, default=d.short_window)
    ap.add_argument("--min-short", type=int, default=d.min_short, help="active days of history before a user is scored")
    ap.add_argument("--recent-window", type=int, default=d.recent_window)
    ap.add_argument("--ref-window", type=int, default=d.ref_window)
    ap.add_argument("--min-ref", type=int, default=d.min_ref)
    ap.add_argument("--no-peer", action="store_true", help="do not subtract the peer group's deviation")
    ap.add_argument("--factors-min-risk", type=float, default=d.factors_min_risk)
    a = ap.parse_args()
    p = paths(a.root)
    if not (os.path.isfile(p["features"]) and os.path.isfile(p["labels"])):
        fail("feature files not found. Finish Phase 2 first (step3_phase2_check.py).")
    cfg = DriftConfig(short_window=a.short_window, min_short=a.min_short, recent_window=a.recent_window,
                      ref_window=a.ref_window, min_ref=a.min_ref, use_peer=not a.no_peer,
                      factors_min_risk=a.factors_min_risk)
    feats = pd.read_csv(p["features"], dtype={"group": str})
    feats["group"] = feats["group"].fillna("")
    t0 = time.time()
    s = score_users(feats, cfg)
    os.makedirs(p["scores_dir"], exist_ok=True)
    s.to_csv(p["scores"], index=False, compression="gzip")
    with open(p["config"], "w") as f:
        json.dump(cfg.to_dict(), f, indent=2)

    scored = s[s["scored"] == 1]
    summary = {
        "active_user_days": int(len(s)), "scored_user_days": int(len(scored)),
        "users": int(s["user_id"].nunique()), "orgs": sorted(s["org_id"].unique().tolist()),
        "days_at_risk_ge_99": int((scored["risk"] >= 99).sum()),
        "days_with_factors": int((s["top_factors"].fillna("") != "").sum()),
        "signal_share_drift": float((scored["signal"] == "drift").mean()) if len(scored) else None,
        "peer_check": cfg.use_peer, "seconds": round(time.time() - t0, 1),
    }
    with open(p["summary"], "w") as f:
        json.dump(summary, f, indent=2)

    print(f"Active user-days: {summary['active_user_days']:,}   scored (past the {cfg.min_short}-day warm-up): {summary['scored_user_days']:,}")
    print(f"Users: {summary['users']}   peer check: {'on' if cfg.use_peer else 'off'}   time: {summary['seconds']:.0f} s")
    print(f"Days with risk >= 99: {summary['days_at_risk_ge_99']:,} (about 1% by construction)   "
          f"days where drift (not spike) is the main signal: {summary['signal_share_drift']:.0%}")

    lab = pd.read_csv(p["labels"])[["org_id", "user_id", "date", "is_insider", "in_window"]]
    top = scored.merge(lab, on=["org_id", "user_id", "date"], how="left").sort_values(
        ["risk", "score_raw"], ascending=False).head(8)
    print("\nHighest-risk user-days (the last column uses labels, for your eyes only):")
    print(f"{'user':10} {'date':11} {'risk':>5} {'signal':6} {'main factor':32} {'in insider window'}")
    for r in top.itertuples():
        try:
            fx = json.loads(r.top_factors)[0]
            what = f"{fx['feature']} {fx['value']} vs {fx['baseline']}"
        except Exception:
            what = ""
        print(f"{r.user_id:10} {r.date:11} {r.risk:5.1f} {r.signal:6} {what:32} {'YES' if r.in_window == 1 else ('insider, outside window' if r.is_insider == 1 else 'no')}")
    print(f"\nWrote {p['scores']} ({os.path.getsize(p['scores']) / 1024**2:.1f} MB)\nWrote {p['config']}\nWrote {p['summary']}")


if __name__ == "__main__":
    main()
