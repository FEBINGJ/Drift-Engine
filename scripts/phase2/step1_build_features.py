"""Step 1 - build the per-user daily feature table from the Phase 1 event files.

    python scripts/phase2/step1_build_features.py

Reads data/processed/users.csv and data/processed/cert/events_*.csv.gz (Phase 1).
Writes data/processed/features/:
    user_day_features.csv.gz   one row per user per calendar day, ~35 behaviour features (NO labels in it)
    user_day_labels.csv.gz     who is an insider and which days are inside their malicious window (evaluation only)
    feature_summary.json
"""
import argparse
import json
import os
import time

import pandas as pd

from _common import SOURCES, event_file, fail, paths
from engine.features.builder import DailyFeatureBuilder, build_features_from_files, make_labels
from engine.features.catalog import BEHAVIOUR_FEATURES, WORK_END_HOUR, WORK_START_HOUR


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--chunksize", type=int, default=1_000_000)
    ap.add_argument("--work-start", type=int, default=WORK_START_HOUR)
    ap.add_argument("--work-end", type=int, default=WORK_END_HOUR)
    a = ap.parse_args()
    p = paths(a.root)
    if not os.path.isfile(p["users"]):
        fail("data/processed/users.csv not found. Finish Phase 1 first (step6_phase1_check.py).")
    files = [event_file(p, s) for s in SOURCES if os.path.isfile(event_file(p, s))]
    have = [os.path.basename(f).replace("events_", "").replace(".csv.gz", "") for f in files]
    if not files:
        fail("no event files in data/processed/cert/. Finish Phase 1 first.")
    if "http" not in have:
        print("WARNING: events_http.csv.gz is missing, so web features will be all zero.")
    print(f"Sources: {', '.join(have)}   working day: {a.work_start}:00 to {a.work_end}:00\n")

    users = pd.read_csv(p["users"], dtype=str)
    t0 = time.time()
    fb = DailyFeatureBuilder(a.work_start, a.work_end)
    feats = build_features_from_files(files, users, a.chunksize, progress=True, builder=fb)
    labels = make_labels(feats, users)

    os.makedirs(p["features_dir"], exist_ok=True)
    feats.to_csv(p["features"], index=False, compression="gzip")
    labels.to_csv(p["labels"], index=False, compression="gzip")

    active = feats[feats["active"] == 1]
    summary = {
        "events_used": int(fb.events_seen),
        "rows": int(len(feats)), "active_rows": int(len(active)),
        "users": int(feats["user_id"].nunique()),
        "orgs": sorted(feats["org_id"].unique().tolist()),
        "date_range": [feats["date"].min(), feats["date"].max()],
        "features": int(len(BEHAVIOUR_FEATURES)),
        "work_hours": [a.work_start, a.work_end],
        "insiders": int(labels.loc[labels["is_insider"] == 1, "user_id"].nunique()),
        "insider_window_days": int(labels["in_window"].sum()),
        "seconds": round(time.time() - t0, 1),
        "sources": have,
    }
    with open(p["summary"], "w") as f:
        json.dump(summary, f, indent=2)

    print(f"\nEvents used: {summary['events_used']:,}")
    print(f"Feature rows (user-days): {summary['rows']:,}   of which active days: {summary['active_rows']:,}")
    print(f"Users: {summary['users']}  in orgs {summary['orgs']}   dates {summary['date_range'][0]} to {summary['date_range'][1]}")
    print(f"Behaviour features: {summary['features']}   insiders: {summary['insiders']}   insider-window days: {summary['insider_window_days']:,}")
    print(f"\nWrote {p['features']} ({os.path.getsize(p['features']) / 1024**2:.1f} MB)")
    print(f"Wrote {p['labels']}\nWrote {p['summary']}\nTime: {summary['seconds'] / 60:.1f} min")


if __name__ == "__main__":
    main()
