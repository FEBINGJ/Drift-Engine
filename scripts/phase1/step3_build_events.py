"""Step 3 - convert logon, device, file and email into common events for the chosen users.

    python scripts/phase1/step3_build_events.py

Reads data/processed/users.csv (from step 2). Writes data/processed/cert/events_<source>.csv.gz.
Content columns are never read. The 1.3 GB email file is the slow one (a few minutes).
"""
import argparse
import os
import time

import pandas as pd

from _common import event_file, fail, paths, guarded
from engine.adapters.cert_adapter import CertAdapter
from engine.adapters.cert_io import write_events


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--chunksize", type=int, default=500_000)
    a = ap.parse_args()
    p = paths(a.root)
    if not os.path.isfile(p["users"]):
        fail("data/processed/users.csv not found. Run step 2 first.")
    users = pd.read_csv(p["users"], dtype=str)
    user_org = dict(zip(users["user_id"], users["org_id"]))
    ad = CertAdapter(p["cert"], user_org=user_org, chunksize=a.chunksize)

    print(f"{'source':8} {'rows read':>12} {'events kept':>12} {'file MB':>9} {'minutes':>8}")
    for src in CertAdapter.SOURCES:
        t0 = time.time()
        n = write_events(ad.iter_events(src), event_file(p, src))
        st = ad.stats[src]
        mb = os.path.getsize(event_file(p, src)) / 1024**2
        print(f"{src:8} {st['rows_read']:>12,} {n:>12,} {mb:>9.1f} {(time.time() - t0) / 60:>8.1f}")
        if n == 0:
            print(f"  WARNING: no {src} events for the chosen users. Check step 1 output.")
    print(f"\nFiles are in {p['events']}\nNext: step 4 (http) and step 5 (EDA).")


if __name__ == "__main__":
    guarded(main)
