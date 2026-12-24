"""Step 2 - choose the users and split them into 3 simulated organisations (cert-a, cert-b, cert-c).

    python scripts/phase1/step2_select_users.py [--orgs 3] [--normals 100] [--seed 42] [--split random|department]

Keeps every insider (about 70) plus a random sample of normal users per org. Writes
data/processed/users.csv and data/processed/selection.json.
"""
import argparse
import json
import os

import pandas as pd

from _common import fail, paths, guarded
from engine.adapters.cert_adapter import CertAdapter, find_answers, read_answers
from engine.adapters.cert_slice import select_users


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--orgs", type=int, default=3)
    ap.add_argument("--normals", type=int, default=100, help="normal users per org")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--split", default="random", choices=["random", "department"])
    ap.add_argument("--root", default=None)
    a = ap.parse_args()
    p = paths(a.root)

    ans = find_answers(p["raw"])
    if not ans:
        fail("answers not found in data/raw (insiders.csv or answers.tar.bz2)")
    users = CertAdapter(p["cert"]).load_users()
    insiders = read_answers(ans)
    logon = os.path.join(p["cert"], "logon.csv")
    cols = [c for c in pd.read_csv(logon, nrows=0).columns if c.strip().lower() == "user"]
    active = set(pd.read_csv(logon, usecols=cols, dtype=str).iloc[:, 0].unique())

    missing = sorted(set(insiders["user_id"]) - set(users["user_id"]))
    sel = select_users(users, insiders, n_orgs=a.orgs, normals_per_org=a.normals, seed=a.seed,
                       split=a.split, active_users=active)
    os.makedirs(p["proc"], exist_ok=True)
    out = sel.copy()
    for c in ("insider_start", "insider_end"):
        out[c] = pd.to_datetime(out[c], utc=True).dt.strftime("%Y-%m-%d %H:%M:%S")
    out.to_csv(p["users"], index=False)

    summary = {
        "seed": a.seed, "split": a.split, "orgs": a.orgs, "normals_per_org": a.normals,
        "users": int(len(sel)), "insiders": int(sel["is_insider"].sum()),
        "per_org": {o: {"users": int(len(g)), "insiders": int(g["is_insider"].sum())} for o, g in sel.groupby("org_id")},
        "insiders_not_in_ldap": missing,
        "users_in_ldap": int(len(users)), "users_in_logon": int(len(active)),
    }
    with open(p["selection"], "w") as f:
        json.dump(summary, f, indent=2)

    print(f"LDAP users: {len(users)}   users seen in logon.csv: {len(active)}   insiders in answers: {len(insiders)}")
    if missing:
        print(f"WARNING: {len(missing)} insiders are not in LDAP/logon and were skipped: {missing[:5]}")
    print(f"\n{'org':8} {'users':>6} {'insiders':>9} {'departments':>12}")
    for o, g in sel.groupby("org_id"):
        print(f"{o:8} {len(g):>6} {int(g['is_insider'].sum()):>9} {g['department'].nunique():>12}")
    print(f"{'total':8} {len(sel):>6} {int(sel['is_insider'].sum()):>9}")
    print("\nScenarios among chosen insiders:", sel.loc[sel["is_insider"], "scenario"].value_counts().to_dict())
    print(f"\nWrote {p['users']}\nWrote {p['selection']}")


if __name__ == "__main__":
    guarded(main)
