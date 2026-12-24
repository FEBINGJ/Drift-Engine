"""Step 3 - build the daily feature table with the WORKSPACE profile. Writes data/processed/workspace_sim/.

    python scripts/phase3_5/step3_build_features.py
    python scripts/phase3_5/step3_build_features.py --tz Asia/Kolkata

Days and hours are read in the organisation's time zone (--tz), not UTC. Labels go to a separate file.
"""
import argparse
import json

import pandas as pd

from _common import fail, need, paths
from engine.adapters.cert_io import read_events
from engine.features.builder import make_labels
from engine.features.profiles import WORKSPACE
from engine.features.workspace_builder import WorkspaceFeatureBuilder


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--tz", default="Asia/Kolkata", help="the organisation's time zone (the simulator uses Asia/Kolkata)")
    a = ap.parse_args()
    p = paths(a.root)
    need(p, "events", "users", hint="Run step2_adapt.py first.")
    users = pd.read_csv(p["users"], dtype={"user_id": str, "group": str}).fillna("")
    try:
        fb = WorkspaceFeatureBuilder(tz=a.tz)
    except Exception as e:  # unknown time zone name
        fail(f"time zone {a.tz!r} not usable: {e}")
    ev = read_events(p["events"], validate=False)
    fb.add_events(ev)
    feats = fb.finalize(users)
    labels = make_labels(feats, users)
    feats.to_csv(p["features"], index=False, compression="gzip")
    labels.to_csv(p["labels"], index=False, compression="gzip")
    summary = {"profile": WORKSPACE.name, "tz": a.tz, "rows": int(len(feats)), "users": int(feats["user_id"].nunique()),
               "active_days": int(feats["active"].sum()), "features": len(WORKSPACE.behaviour),
               "events": int(fb.events_seen)}
    json.dump(summary, open(p["features"].replace("user_day_features.csv.gz", "feature_summary.json"), "w"), indent=1)
    print(f"{summary['events']:,} events -> {summary['rows']:,} user-days for {summary['users']} users "
          f"({summary['active_days']:,} active), {summary['features']} behaviour features, time zone {a.tz}.")
    top = feats[feats["active"] == 1][WORKSPACE.behaviour].astype(float).describe().T[["mean", "max"]].round(2)
    print("\nBusiest features (mean per active day, max):")
    print(top.sort_values("mean", ascending=False).head(8).to_string())
    print("\nNext: python scripts/phase3_5/step4_score_and_evaluate.py")


if __name__ == "__main__":
    main()
