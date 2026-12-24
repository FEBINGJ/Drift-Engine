"""Step 5 - the Phase 3.5 gate. Prints PHASE 3.5 COMPLETE only if everything is in place.

    python scripts/phase3_5/step5_phase3_5_check.py

It re-reads the files the earlier steps wrote and checks the contract, the privacy rules, the time-zone handling,
the scoring (including "no look-ahead") and that the Phase 1 to 3 profile (cert) is untouched.
"""
import argparse
import gzip
import json
import os

import numpy as np
import pandas as pd

from _common import KEYS, paths
from engine.baseline.profile import DriftConfig
from engine.drift.scoring import score_users
from engine.features.catalog import FEATURE_NAMES
from engine.features.profiles import CERT, WORKSPACE
from engine.schema.event import EventType, validate_frame

RESULTS, INFO = [], []
NEW_TYPES = ["drive_view", "drive_download", "drive_edit", "drive_delete", "drive_share", "drive_copy", "oauth_grant"]


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    a = ap.parse_args()
    p = paths(a.root)

    check("the cert profile is unchanged (Phase 1 to 3 features)", CERT.names == FEATURE_NAMES and len(CERT.behaviour) == 31,
          f"{len(CERT.behaviour)} behaviour features")
    check("the 7 Workspace event types are in the schema", all(t in {e.value for e in EventType} for t in NEW_TYPES))
    check("workspace profile has unique features", len(set(WORKSPACE.names)) == len(WORKSPACE.names),
          f"{len(WORKSPACE.behaviour)} behaviour features")

    need = ("meta", "directory", "truth", "truth_days", "events", "users", "features", "labels", "scores")
    have = all(os.path.isfile(p[k]) for k in need)
    check("raw, processed and score files exist (steps 1 to 4 ran)", have)
    check("outputs exist", all(os.path.isfile(os.path.join(p["out"], f)) for f in
                               ("detector_comparison.csv", "scenario_detection.csv", "workspace_eval_summary.json",
                                "workspace_report.md", "workspace_examples.png")))
    if have:
        meta = json.load(open(p["meta"]))
        ev = pd.read_csv(p["events"], dtype=str)
        valid = True
        try:
            validate_frame(ev.copy())
        except Exception as e:  # noqa: BLE001
            valid = False
            INFO.append(f"validation error: {e}")
        check("events follow the common event contract", valid, f"{len(ev):,} events")
        seen = set(ev["event_type"])
        check("all 7 new Workspace event types occur", set(NEW_TYPES) <= seen, f"missing: {sorted(set(NEW_TYPES) - seen)}")
        check("event times are UTC", ev["timestamp"].str.contains(r"(?:Z|\+00:00)$").all())

        with gzip.open(p["events"], "rt", encoding="utf-8") as f:
            text = f.read()
        check("privacy: no e-mail address anywhere in the events", "@" not in text)
        check("privacy: no document title in the events", "Confidential plan" not in text)
        raw_ids = set()
        with open(os.path.join(p["raw"], "drive.jsonl"), encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i > 300:
                    break
                for e in json.loads(line)["events"]:
                    raw_ids |= {q["value"] for q in e["parameters"] if q["name"] == "doc_id"}
        check("privacy: no raw document id in the events", not any(x in text for x in raw_ids), f"{len(raw_ids)} ids checked")
        users = pd.read_csv(p["users"], dtype=str).fillna("")
        check("privacy: users file has no e-mail or name", not any("@" in c or "name" in c.lower() for c in users.columns)
              and not users.apply(lambda col: col.str.contains("@")).any().any())
        check("peer groups come from the organisational unit", users["group"].str.startswith("/").all(),
              f"{sorted(users['group'].unique())}")

        feats = pd.read_csv(p["features"], dtype={"user_id": str, "group": str}).fillna({"group": ""})
        check("feature table has exactly the workspace columns", list(feats.columns) == WORKSPACE.columns)
        check("no label columns in the feature table", not ({"is_insider", "in_window", "scenario"} & set(feats.columns)))
        cnt = [c for c in WORKSPACE.names if WORKSPACE.kind_of[c] in ("count", "rare")]
        check("counts are never negative", bool((feats[cnt] >= 0).all().all()))
        hrs = feats[WORKSPACE.hour_features]
        check("hours are between 0 and 24", int(((hrs < 0) | (hrs > 24)).sum().sum()) == 0)
        gaps = feats.groupby("user_id")["date"].apply(lambda s: (pd.to_datetime(s).diff().dropna().dt.days == 1).all())
        check("every user has a dense calendar (no missing days)", bool(gaps.all()))
        check("peer group is filled for every user-day", bool((feats["group"] != "").all()))

        # time zone: attacks at 21:00 to 24:00 and 02:00 to 05:00 local must land on the right local day as off hours
        td = pd.read_csv(p["truth_days"], dtype={"user_id": str})
        night = td[td["scenario"] == "night_mass_download"].merge(feats, on=["user_id", "date"])
        check("night downloads land on the right local day and count as off hours",
              len(night) > 0 and bool((night["offhours_drive_download"] >= 10).all()),
              f"{len(night)} attack days, min off-hours downloads {int(night['offhours_drive_download'].min()) if len(night) else 'n/a'}")

        s = pd.read_csv(p["scores"], dtype={"top_factors": str, "user_id": str})
        s["top_factors"] = s["top_factors"].fillna("")
        act = feats[feats["active"] == 1]
        check("one score row per active user-day", len(s) == len(act) and not s.duplicated(KEYS).any(), f"{len(s):,} rows")
        sc = s[s["scored"] == 1]
        check("risk is between 0 and 100 on scored days", bool(sc["risk"].between(0, 100).all()) and len(sc) > 0.3 * len(s),
              f"{len(sc):,} scored")
        hi = s[(s["risk"] >= 90) & (s["top_factors"] != "")]
        fam = set(WORKSPACE.group_of.values())
        ok = len(hi) > 0
        for t in hi["top_factors"].head(1000):
            try:
                ok &= all(x["group"] in fam for x in json.loads(t))
            except Exception:
                ok = False
        check("high-risk days list contributing factors from the workspace families", ok, f"{len(hi):,} high-risk days")

        cut = sorted(feats["date"].unique())[int(0.6 * feats["date"].nunique())]
        part = score_users(feats[feats["date"] <= cut], DriftConfig(), profile="workspace")
        m = part.merge(s, on=KEYS, suffixes=("_p", "_f"))
        raws = ["spike_raw", "drift_raw", "score_raw", "score_raw_np"]
        check("no look-ahead: scores up to a date do not change when later data is removed",
              len(m) == len(part) and all(np.allclose(m[c + "_p"], m[c + "_f"], equal_nan=True) for c in raws),
              f"{len(m):,} days compared up to {cut}")

        ev_sum = os.path.join(p["out"], "workspace_eval_summary.json")
        if os.path.isfile(ev_sum):
            e = json.load(open(ev_sum))
            full = e["headline"]["Spike + drift + peer check"]
            check("most attacked accounts are caught at the alert budget", full["detected"] >= 0.5 * full["of"],
                  f"{full['detected']} of {full['of']}")
            exp = sum(r["right_family_in_top3"] for r in e["scenarios"])
            acc = sum(r["accounts"] for r in e["scenarios"])
            check("the right factor family is among the top 3 for most attacks", exp >= 0.6 * acc, f"{exp} of {acc}")
            if e.get("audit_week"):
                w = e["audit_week"]
                check("peer check calms the harmless audit week",
                      w["alert_share_with_peer_check"] <= w["alert_share_without_peer_check"] and w["alert_share_with_peer_check"] < 0.1,
                      f"{w['alert_share_without_peer_check']:.0%} without, {w['alert_share_with_peer_check']:.0%} with")
            for k, v in e["headline"].items():
                INFO.append(f"{k}: {v['detected']} of {v['of']} attacked accounts caught, {v['false_alerts_per_normal_user_30d']:.2f} "
                            f"false alert days per normal user per 30 active days (simulated attacks, not real accuracy)")

    width = max(len(n) for n, _, _ in RESULTS)
    for n, ok, d in RESULTS:
        print(f"  [{'PASS' if ok else 'FAIL'}] {n:<{width}}  {d}")
    for line in INFO:
        print(f"  [INFO] {line}")
    bad = [n for n, ok, _ in RESULTS if not ok]
    print("\n" + ("PHASE 3.5 COMPLETE" if not bad else f"NOT COMPLETE: {len(bad)} check(s) failed. Copy this output to Claude."))


if __name__ == "__main__":
    main()
