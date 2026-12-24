"""Shared paths for the Phase 2 scripts. Every script can be run from any folder."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SOURCES = ["logon", "device", "file", "email", "http"]


def paths(root=None):
    root = os.path.abspath(root or ROOT)
    proc = os.path.join(root, "data", "processed")
    feat = os.path.join(proc, "features")
    return {
        "root": root,
        "proc": proc,
        "users": os.path.join(proc, "users.csv"),
        "events": os.path.join(proc, "cert"),
        "features_dir": feat,
        "features": os.path.join(feat, "user_day_features.csv.gz"),
        "labels": os.path.join(feat, "user_day_labels.csv.gz"),
        "summary": os.path.join(feat, "feature_summary.json"),
        "out": os.path.join(root, "outputs", "phase2"),
        "phase1_out": os.path.join(root, "outputs", "phase1"),
    }


def event_file(p, source):
    return os.path.join(p["events"], f"events_{source}.csv.gz")


def fail(msg):
    print(f"\nSTOP: {msg}")
    sys.exit(1)
