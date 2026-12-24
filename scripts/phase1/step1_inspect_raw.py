"""Step 1 - look at the REAL CERT files before converting anything.

    python scripts/phase1/step1_inspect_raw.py [--http]

Prints the real column names and a few sample rows (content columns are masked), then checks them against
what the adapter expects. If a column is missing it tells you exactly which, and what the file really has.
--http also reads the first rows of http.csv from the archive (can take a few minutes).
"""
import argparse
import bz2
import os
import tarfile

import pandas as pd

from _common import fail, paths, guarded
from engine.adapters.cert_adapter import COLUMNS, _norm, find_answers, read_answers

CONTENT_COLS = {"content"}


def show(path, source):
    header = list(pd.read_csv(path, nrows=0).columns)
    print(f"\n[{os.path.basename(path)}]  {os.path.getsize(path) / 1024**2:,.1f} MB")
    print("  columns:", header)
    sample = pd.read_csv(path, nrows=3, dtype=str)
    for c in sample.columns:
        if _norm(c) in CONTENT_COLS:
            sample[c] = "<masked>"
        if _norm(c) in {"to", "cc", "bcc", "from", "employee_name", "email"}:
            sample[c] = "<masked>"
    print(sample.to_string(index=False, max_colwidth=40))
    if source in COLUMNS:
        have = {_norm(c) for c in header}
        missing = sorted(COLUMNS[source]["required"] - have)
        extra_ok = sorted(COLUMNS[source]["optional"] & have)
        print(f"  needed columns missing: {missing or 'none'}   optional columns present: {extra_ok or 'none'}")
        return not missing
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", action="store_true", help="also peek at http.csv inside the archive")
    ap.add_argument("--root", default=None)
    a = ap.parse_args()
    p = paths(a.root)
    if not os.path.isdir(p["cert"]):
        fail(f"{p['cert']} not found. Run scripts/extract_cert_small.py first.")

    ok = True
    for src in ("logon", "device", "file", "email"):
        f = os.path.join(p["cert"], f"{src}.csv")
        if not os.path.isfile(f):
            print(f"\n[{src}.csv] NOT FOUND in {p['cert']}")
            ok = False
            continue
        ok &= show(f, src)

    psy = os.path.join(p["cert"], "psychometric.csv")
    if os.path.isfile(psy):
        print(f"\n[psychometric.csv] columns: {list(pd.read_csv(psy, nrows=0).columns)}  (not used in Phase 1)")

    ldap = os.path.join(p["cert"], "LDAP")
    files = sorted(f for f in os.listdir(ldap) if f.lower().endswith(".csv")) if os.path.isdir(ldap) else []
    print(f"\n[LDAP] {len(files)} monthly files" + (f", {files[0]} ... {files[-1]}" if files else ""))
    if files:
        hdr = [_norm(c) for c in pd.read_csv(os.path.join(ldap, files[-1]), nrows=0).columns]
        print("  columns:", hdr)
        if "user_id" not in hdr:
            print("  needed columns missing: ['user_id']")
            ok = False
    else:
        ok = False

    ans = find_answers(p["raw"])
    print(f"\n[answers] {ans}")
    if ans:
        try:
            df = read_answers(ans)
            print(f"  insiders for r4.2: {len(df)}")
            print("  scenarios:", df["scenario"].value_counts().to_dict())
            print(df.head(3).to_string(index=False))
        except Exception as e:  # show the problem instead of a traceback
            print("  PROBLEM:", e)
            ok = False
    else:
        print("  not found: put insiders.csv (extracted) or answers.tar.bz2 in data/raw")
        ok = False

    if a.http:
        if not p["archive"]:
            fail("r4.2.tar.bz2 not found in data/raw")
        print("\n[http.csv] reading the archive until http.csv ... (a few minutes)")
        with bz2.BZ2File(p["archive"], "rb") as s, tarfile.open(fileobj=s, mode="r|") as tar:
            for m in tar:
                if m.isfile() and os.path.basename(m.name).lower() == "http.csv":
                    f = tar.extractfile(m)
                    hdr = list(pd.read_csv(f, nrows=0).columns)
                    print("  columns:", hdr)
                    have = {_norm(c) for c in hdr}
                    missing = sorted(COLUMNS["http"]["required"] - have)
                    print(f"  needed columns missing: {missing or 'none'}")
                    ok &= not missing
                    break
            else:
                print("  http.csv not found in the archive")
                ok = False

    print("\n" + ("RESULT: the real files match what the adapter expects. Go to step 2."
                  if ok else "RESULT: something does not match. Copy this whole output to Claude; the adapter is a one-line fix."))


if __name__ == "__main__":
    guarded(main)
