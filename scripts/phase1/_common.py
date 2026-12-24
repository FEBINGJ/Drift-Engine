"""Shared paths for the Phase 1 scripts. Every script can be run from any folder."""
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def paths(root=None):
    root = os.path.abspath(root or ROOT)
    raw = os.path.join(root, "data", "raw")
    proc = os.path.join(root, "data", "processed")
    archives = [p for p in glob.glob(os.path.join(raw, "*.tar.bz2")) if "r4.2" in os.path.basename(p).lower()]
    return {
        "root": root,
        "raw": raw,
        "cert": os.path.join(raw, "r4.2"),
        "archive": archives[0] if archives else None,
        "proc": proc,
        "events": os.path.join(proc, "cert"),
        "users": os.path.join(proc, "users.csv"),
        "selection": os.path.join(proc, "selection.json"),
        "out": os.path.join(root, "outputs", "phase1"),
    }


def event_file(p, source):
    return os.path.join(p["events"], f"events_{source}.csv.gz")


def fail(msg):
    print(f"\nSTOP: {msg}")
    sys.exit(1)


def guarded(main):
    """Run main(); turn the expected file problems into a short message instead of a traceback."""
    from engine.adapters.cert_adapter import CertFormatError
    try:
        main()
    except CertFormatError as e:
        print(f"\nSTOP: the data does not look the way the adapter expects.\n  {e}")
        print("Copy this message to Claude: it is a one-line fix in engine/adapters/cert_adapter.py.")
        sys.exit(2)
    except FileNotFoundError as e:
        print(f"\nSTOP: file not found: {e}\nRun the earlier steps first (see docs/phase-1-runbook.md).")
        sys.exit(2)
