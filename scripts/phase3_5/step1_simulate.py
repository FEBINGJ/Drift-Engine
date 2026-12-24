"""Step 1 - simulate a Google Workspace domain: normal staff plus injected attacks. Writes data/raw/workspace_sim/.

    python scripts/phase3_5/step1_simulate.py
    python scripts/phase3_5/step1_simulate.py --severity 0.3      (subtler attacks, a harder test)

The output has the same JSON shape as the Google Reports API (login.jsonl, drive.jsonl, token.jsonl) plus a
Directory-style user list and the ground truth. Nothing here is real: users, documents, IPs and countries are made up.
"""
import argparse
import json
import os

from _common import fail, paths
from simulator.workspace_sim import simulate, write_sim


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--users", type=int, default=60)
    ap.add_argument("--days", type=int, default=120)
    ap.add_argument("--insiders", type=int, default=8)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--severity", type=float, default=1.0, help="1.0 = default attacks, 0.3 = subtle")
    a = ap.parse_args()
    p = paths(a.root)
    if a.days < 90:
        fail("use at least --days 90, the engine needs a few weeks of history before it scores a user.")
    res = simulate(n_users=a.users, days=a.days, seed=a.seed, severity=a.severity, n_insiders=a.insiders)
    write_sim(res, p["raw"])
    m = res.meta
    print(f"Simulated {m['n_users']} users over {m['days']} days from {m['start']} (time zone {m['tz']}).")
    print(f"Raw items written: {m['items']}")
    print(f"Attackers: {int(res.truth['is_insider'].sum())}  scenarios: "
          f"{res.truth[res.truth['is_insider']]['scenario'].value_counts().to_dict()}")
    print(f"Audit week in /Finance (a harmless population-wide shift): {m['audit_week_days'][0]} to {m['audit_week_days'][-1]}")
    print(f"\nFiles in {p['raw']}:  {', '.join(sorted(os.listdir(p['raw'])))}")
    print("Next: python scripts/phase3_5/step2_adapt.py")


if __name__ == "__main__":
    main()
