"""Step 4 - stream http.csv out of the archive (it is never saved) and keep only the chosen users' web visits.

    python scripts/phase1/step4_stream_http.py [--limit-chunks N]

Try --limit-chunks 3 first (about one minute). The full run reads ~14 GB of text through bz2, so it takes a
long time (tens of minutes). It prints progress after every chunk, and writes the file only at the end,
so if you stop it nothing half-finished is left behind. Only the domain is kept, never the page text.
"""
import argparse
import os

import pandas as pd

from _common import event_file, fail, paths, guarded
from engine.adapters.cert_http import iter_http_events
from engine.adapters.cert_io import write_events


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit-chunks", type=int, default=None, help="trial run: stop after N chunks of 500k rows")
    ap.add_argument("--source", default=None, help="path to r4.2.tar.bz2 or an extracted http.csv")
    ap.add_argument("--chunksize", type=int, default=500_000)
    ap.add_argument("--root", default=None)
    a = ap.parse_args()
    p = paths(a.root)
    if not os.path.isfile(p["users"]):
        fail("data/processed/users.csv not found. Run step 2 first.")
    src = a.source or p["archive"]
    if not src or not os.path.isfile(src):
        fail("r4.2.tar.bz2 not found in data/raw (pass --source <path>)")
    users = pd.read_csv(p["users"], dtype=str)
    user_org = dict(zip(users["user_id"], users["org_id"]))

    out = event_file(p, "http")
    if a.limit_chunks:
        out = out.replace("events_http", "events_http_trial")
        print(f"TRIAL RUN: first {a.limit_chunks} chunks only -> {out}")
    stats = {}
    n = write_events(iter_http_events(src, user_org, a.chunksize, a.limit_chunks, stats, progress=True), out)
    print(f"\nRows read: {stats['rows_read']:,}   web visits kept: {n:,}   time: {stats['seconds'] / 60:.1f} min")
    print(f"Wrote {out} ({os.path.getsize(out) / 1024**2:.1f} MB)")
    if a.limit_chunks:
        print("Trial finished. Run again without --limit-chunks for the real file.")
    elif n == 0:
        print("WARNING: no events kept. Check http.csv's user column against users.csv.")


if __name__ == "__main__":
    guarded(main)
