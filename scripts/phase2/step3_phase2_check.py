"""Step 3 - the Phase 2 gate. Prints PHASE 2 COMPLETE only if everything is in place.

    python scripts/phase2/step3_phase2_check.py [--skip-count]

--skip-count skips re-counting every row of the Phase 1 event files (saves about a minute on the full data).
"""
import argparse
import gzip
import json
import os

import numpy as np
import pandas as pd

from _common import SOURCES, event_file, paths
from engine.features.catalog import FEATURE_NAMES, HOUR_FEATURES, ID_COLUMNS, LABEL_COLUMNS

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))


def count_rows(path):
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
        return sum(1 for _ in fh) - 1  # minus header


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--skip-count", action="store_true")
    a = ap.parse_args()
    p = paths(a.root)

    ok_files = os.path.isfile(p["features"]) and os.path.isfile(p["labels"]) and os.path.isfile(p["summary"])
    check("feature, label and summary files exist", ok_files)
    if ok_files:
        f = pd.read_csv(p["features"])
        lab = pd.read_csv(p["labels"])
        users = pd.read_csv(p["users"], dtype=str)
        summ = json.load(open(p["summary"]))

        check("feature columns are exactly ID columns + feature catalogue", list(f.columns) == ID_COLUMNS + FEATURE_NAMES)
        check("no labels inside the feature table", not ({"is_insider", "in_window", "scenario"} & set(f.columns)))
        check("label columns are as expected", list(lab.columns) == LABEL_COLUMNS)
        check("one row per user per day", not f.duplicated(["user_id", "date"]).any(), f"{len(f):,} rows")
        check("labels line up with features row by row",
              len(lab) == len(f) and (lab["user_id"].values == f["user_id"].values).all()
              and (lab["date"].values == f["date"].values).all())

        counts = [c for c in FEATURE_NAMES if c not in HOUR_FEATURES]
        check("no empty values in count features", not f[counts].isna().any().any())
        check("no negative values", not (f[counts].select_dtypes("number") < 0).any().any())
        check("hour features are empty exactly when there was no logon / no activity",
              bool((f["first_logon_hour"].isna() == (f["logon_count"] == 0)).all())
              and bool((f["active_span_hours"].isna() == (f["total_events"] == 0)).all()))
        hrs = f[["first_logon_hour", "last_logoff_hour", "active_span_hours"]]
        check("hours are within 0 to 24 (empty values ignored)", int(((hrs < 0) | (hrs > 24)).sum().sum()) == 0)
        check("off-hours counts never exceed the totals",
              bool((f["offhours_logon_count"] <= f["logon_count"]).all() and (f["offhours_web"] <= f["web_count"]).all()
                   and f["offhours_event_share"].between(0, 1).all()))
        check("new things never exceed distinct things",
              bool((f["n_new_pcs"] <= f["n_pcs"]).all() and (f["web_new_domains"] <= f["web_unique_domains"]).all()))
        check("active flag matches total_events", bool((f["active"] == (f["total_events"] > 0).astype(int)).all()))

        # dense calendar: rows per user = days between first and last date + 1
        g = f.groupby("user_id")["date"].agg(["min", "max", "size"])
        span = (pd.to_datetime(g["max"]) - pd.to_datetime(g["min"])).dt.days + 1
        check("no missing calendar days per user", bool((span == g["size"]).all()))
        check("user_day_index starts at 0 for every user",
              bool((f.groupby("user_id")["user_day_index"].min() == 0).all()))

        chosen = set(users["user_id"])
        check("features cover at least 95% of the chosen users", f["user_id"].nunique() >= 0.95 * len(chosen),
              f"{f['user_id'].nunique()} of {len(chosen)}")
        check("only chosen users", set(f["user_id"]) <= chosen)
        ins = lab[lab["is_insider"] == 1]["user_id"].unique()
        with_w = lab[lab["in_window"] == 1]["user_id"].nunique()
        check("most insiders have days inside their window", len(ins) > 0 and with_w >= 0.8 * len(ins),
              f"{with_w} of {len(ins)}")
        check("every org has at least one insider with window days",
              lab[lab["in_window"] == 1]["org_id"].nunique() == lab["org_id"].nunique())

        if not a.skip_count:
            total = 0
            for s in SOURCES:
                if os.path.isfile(event_file(p, s)):
                    total += count_rows(event_file(p, s))
            check("every Phase 1 event is counted in the features", int(f["total_events"].sum()) == total
                  and summ["events_used"] == total, f"features {int(f['total_events'].sum()):,} vs events {total:,}")

    for name in ("1_feature_sparsity.png", "2_insider_vs_normal.png", "3_week_profile.png", "4_correlation.png",
                 "feature_report.md", "feature_stats.csv", "feature_eda_summary.json"):
        check(f"outputs/phase2/{name}", os.path.isfile(os.path.join(p["out"], name)))
    doc = os.path.join(p["root"], "docs", "feature-dictionary.md")
    check("docs/feature-dictionary.md exists", os.path.isfile(doc))

    width = max(len(n) for n, _, _ in RESULTS)
    for n, ok, d in RESULTS:
        print(f"  [{'PASS' if ok else 'FAIL'}] {n:<{width}}  {d}")
    bad = [n for n, ok, _ in RESULTS if not ok]
    print("\n" + ("PHASE 2 COMPLETE" if not bad else f"NOT COMPLETE: {len(bad)} check(s) failed. Copy this output to Claude."))


if __name__ == "__main__":
    main()
