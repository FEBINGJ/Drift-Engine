"""Shared helpers for the Phase 6b scripts. Every script can be run from any folder."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

DEMO_ORG = "ws-upload"
DEMO_ADMIN = "admin@ws-upload.example"
SUMMARY = os.path.join(ROOT, "outputs", "phase6b", "demo_summary.json")
# values placed in the demo files on purpose, to prove they never reach the database or the upload history
SENTINEL_CONTENT = "CONFIDENTIAL-PAYROLL-PLAN"      # in a column that is not an event field
SENTINEL_BAD_IP = "999.1.1.1"                       # a row that must be rejected
SENTINEL_SUBJECT = "payroll-secret-subject"         # in a content-like attribute key, must be rejected


def fail(msg):
    print(f"\nSTOP: {msg}")
    sys.exit(1)


def sim_dir(root=None):
    return os.path.join(os.path.abspath(root or ROOT), "data", "processed", "workspace_sim")
