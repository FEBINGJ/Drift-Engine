"""Shared paths and helpers for the Phase 3.5 scripts. Every script can be run from any folder."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

ORG_ID = "ws-demo"
KEYS = ["org_id", "user_id", "date"]


def paths(root=None):
    root = os.path.abspath(root or ROOT)
    raw = os.path.join(root, "data", "raw", "workspace_sim")
    proc = os.path.join(root, "data", "processed", "workspace_sim")
    return {
        "root": root, "raw": raw, "proc": proc,
        "meta": os.path.join(raw, "meta.json"),
        "directory": os.path.join(raw, "directory.json"),
        "truth": os.path.join(raw, "truth.csv"),
        "truth_days": os.path.join(raw, "truth_days.csv"),
        "events": os.path.join(proc, "events_workspace.csv.gz"),
        "users": os.path.join(proc, "users.csv"),
        "features": os.path.join(proc, "user_day_features.csv.gz"),
        "labels": os.path.join(proc, "user_day_labels.csv.gz"),
        "scores": os.path.join(proc, "user_day_scores.csv.gz"),
        "adapt_stats": os.path.join(proc, "adapter_stats.json"),
        "out": os.path.join(root, "outputs", "phase3_5"),
    }


def fail(msg):
    print(f"\nSTOP: {msg}")
    sys.exit(1)


def need(p, *keys, hint="Run the earlier steps first."):
    for k in keys:
        if not os.path.isfile(p[k]):
            fail(f"{p[k]} not found. {hint}")
