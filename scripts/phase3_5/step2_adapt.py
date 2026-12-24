"""Step 2 - run the Workspace adapter: raw Reports API items to common-format events. Writes data/processed/workspace_sim/.

    python scripts/phase3_5/step2_adapt.py

This is the same code the Phase 6b connector will run on real Google data. It keeps metadata only, replaces document
ids by a keyed hash, and never writes an e-mail address. The script ends with a privacy scan of what it wrote.
"""
import argparse
import json
import os

import pandas as pd

from _common import ORG_ID, fail, need, paths
from engine.adapters.cert_io import write_events
from engine.adapters.workspace_adapter import WorkspaceAdapter, read_jsonl, users_from_directory
from simulator.workspace_sim import DOMAIN, SimGeo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--secret", default="phase-3-5-demo-secret", help="key for the document hash (keep it constant)")
    a = ap.parse_args()
    p = paths(a.root)
    need(p, "directory", "truth", hint="Run step1_simulate.py first.")

    ad = WorkspaceAdapter(ORG_ID, domains=[DOMAIN], secret=a.secret, geo=SimGeo())
    seen = {"doc_id": set(), "title": set(), "email": set()}

    def stream():
        for app in ("login", "drive", "token"):
            f = os.path.join(p["raw"], f"{app}.jsonl")
            if not os.path.isfile(f):
                fail(f"{f} not found. Run step1_simulate.py first.")
            for it in read_jsonl(f):
                if len(seen["doc_id"]) < 400 and app == "drive":  # remember what must NOT appear in the output
                    for ev in it["events"]:
                        for q in ev.get("parameters", []):
                            if q["name"] == "doc_id":
                                seen["doc_id"].add(q["value"])
                            if q["name"] == "doc_title":
                                seen["title"].add(q["value"])
                seen["email"].add(it["actor"]["email"])
                yield it

    n = write_events(ad.convert_chunks(stream()), p["events"])
    directory = json.load(open(p["directory"]))
    users = users_from_directory(directory, ORG_ID)
    truth = pd.read_csv(p["truth"], dtype={"user_id": str}).fillna("")
    users = users.merge(truth, on="user_id", how="left")
    users.to_csv(p["users"], index=False)
    json.dump(dict(ad.stats), open(p["adapt_stats"], "w"), indent=1, sort_keys=True)

    print(f"Wrote {n:,} events to {p['events']}")
    print(f"Users: {len(users)}, peer groups (organisational units): {sorted(users['group'].unique())}")
    kept = {k[5:]: v for k, v in ad.stats.items() if k.startswith("kept:")}
    skipped = {k[8:]: v for k, v in ad.stats.items() if k.startswith("skipped:")}
    print(f"Event types kept: {kept}")
    print(f"Skipped (not used in this version): {skipped if skipped else 'none'}")

    # privacy scan: the output must not contain e-mail addresses, document titles or raw document ids
    import gzip
    with gzip.open(p["events"], "rt", encoding="utf-8") as f:
        text = f.read()
    bad = []
    if "@" in text:
        bad.append("an e-mail address ('@')")
    if any(t in text for t in seen["title"]):
        bad.append("a document title")
    if any(d in text for d in seen["doc_id"]):
        bad.append("a raw document id")
    if bad:
        fail("privacy scan FAILED, the events file contains " + ", ".join(bad))
    print(f"Privacy scan: clean (no e-mail, no title, none of {len(seen['doc_id'])} sampled raw document ids).")
    print("Next: python scripts/phase3_5/step3_build_features.py")


if __name__ == "__main__":
    main()
