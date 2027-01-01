"""Shared helpers for the Phase 6c scripts. Every script can be run from any folder."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

DEMO_ORG = "ws-model"
DEMO_ADMIN = "admin@ws-model.example"
SUMMARY = os.path.join(ROOT, "outputs", "phase6c", "demo_summary.json")
FEDERATED_FILE = os.path.join(ROOT, "data", "processed", "federated", "federated_global.pt")


def fail(msg):
    print(f"\nSTOP: {msg}")
    sys.exit(1)


def sim_dir(root=None):
    return os.path.join(os.path.abspath(root or ROOT), "data", "processed", "workspace_sim")
