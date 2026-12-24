"""Step 6 - the Phase 1 gate. Prints PHASE 1 COMPLETE only if everything is in place.

    python scripts/phase1/step6_phase1_check.py
"""
import argparse
import json
import os

import pandas as pd

from _common import event_file, paths
from engine.adapters.cert_io import read_events
from engine.schema.event import EVENT_COLUMNS, validate_frame

ALLOWED_KEYS = {"ext", "recipients", "external", "size", "attachments", "domain"}
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--allow-no-http", action="store_true", help="accept Phase 1 without the http file")
    a = ap.parse_args()
    p = paths(a.root)

    users = None
    if os.path.isfile(p["users"]):
        users = pd.read_csv(p["users"], dtype=str)
        users["is_insider"] = users["is_insider"].astype(str).str.lower() == "true"
    check("users.csv exists", users is not None, p["users"])
    if users is not None:
        check("every user has one org and one row", users["user_id"].is_unique and users["org_id"].notna().all(),
              f"{len(users)} users")
        n_ins = int(users["is_insider"].sum())
        check("insiders present (at least 10)", n_ins >= 10, f"{n_ins} insiders")
        per = users.groupby("org_id")["is_insider"].sum()
        check("every org has at least 1 insider", bool((per >= 1).all()) and len(per) >= 2, per.to_dict())
        check("insider windows are filled", users.loc[users["is_insider"], ["insider_start", "insider_end"]].notna().all().all())
        check("no names or e-mail columns", not any(("name" in c or "mail" in c) for c in users.columns), list(users.columns))

    known = set(users["user_id"]) if users is not None else set()
    for src in ("logon", "device", "file", "email", "http"):
        f = event_file(p, src)
        if not os.path.isfile(f):
            ok = src == "http" and a.allow_no_http
            check(f"events_{src}.csv.gz exists", ok, "missing" + (" (allowed)" if ok else ""))
            continue
        head = read_events(f, validate=False).head(0)
        check(f"events_{src}: columns are the event contract", list(head.columns) == EVENT_COLUMNS)
        sample = pd.read_csv(f, nrows=50_000, dtype=str)
        check(f"events_{src}: has events", len(sample) > 0, f"{len(sample)}+ rows in sample")
        if len(sample) == 0:
            continue
        try:
            validate_frame(sample)
            valid = True
        except ValueError as e:
            valid = False
            print("   ", e)
        check(f"events_{src}: passes validate_frame", valid)
        check(f"events_{src}: only chosen users", set(sample["user_id"]) <= known)
        keys = set()
        for s in sample["attributes"].dropna().head(5000):
            keys |= set(json.loads(s))
        check(f"events_{src}: attributes hold only allowed keys (no content)", keys <= ALLOWED_KEYS, sorted(keys))

    for name in ("1_events_per_day.png", "2_logon_hours.png", "3_insider_window.png", "4_users_per_org.png",
                 "eda_summary.json", "eda_report.md", "user_day_counts.csv.gz"):
        check(f"outputs/phase1/{name}", os.path.isfile(os.path.join(p["out"], name)))
    summ = os.path.join(p["out"], "eda_summary.json")
    if os.path.isfile(summ):
        s = json.load(open(summ))
        check("EDA saw events for most users", s["users_with_events"] >= 0.9 * s["users"],
              f"{s['users_with_events']} of {s['users']}")
        check("http included in EDA", s["http_included"] or a.allow_no_http)

    width = max(len(n) for n, _, _ in RESULTS)
    for n, ok, d in RESULTS:
        print(f"  [{'PASS' if ok else 'FAIL'}] {n:<{width}}  {d if d != '' else ''}")
    bad = [n for n, ok, _ in RESULTS if not ok]
    print("\n" + ("PHASE 1 COMPLETE" if not bad else f"NOT COMPLETE: {len(bad)} check(s) failed. Fix those, rerun the step named in the failed line, then rerun this."))


if __name__ == "__main__":
    main()
