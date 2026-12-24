"""Choose which CERT users go into the project, and split them into simulated organisations.

The full CERT r4.2 has ~1,000 users and only ~70 insiders. We keep every insider and a random sample
of normal users, then deal them into 3 organisations (cert-a, cert-b, cert-c). Each organisation is one
federated-learning client later. Two ways to split:

  split="random"      every org looks alike (easy case)
  split="department"  each org gets different departments (non-IID: the realistic, harder case)

The selection is deterministic for a given seed.
"""
from __future__ import annotations

from typing import List, Optional

import numpy as np
import pandas as pd

OUT_COLUMNS = ["org_id", "user_id", "role", "department", "group",
               "is_insider", "scenario", "insider_start", "insider_end"]


def org_ids(n_orgs: int) -> List[str]:
    return [f"cert-{chr(ord('a') + i)}" for i in range(n_orgs)]


def select_users(users: pd.DataFrame, insiders: pd.DataFrame, n_orgs: int = 3, normals_per_org: int = 100,
                 seed: int = 42, split: str = "random", active_users: Optional[set] = None) -> pd.DataFrame:
    """Return the chosen users with their org, and who is an insider (and when).

    users: user_id, role, department, group (from CertAdapter.load_users)
    insiders: user_id, scenario, start, end (from read_answers)
    active_users: optional set of users that actually appear in the logs (others are skipped)
    """
    if split not in ("random", "department"):
        raise ValueError("split must be 'random' or 'department'")
    rng = np.random.default_rng(seed)
    u = users.drop_duplicates("user_id").copy()
    if active_users is not None:
        u = u[u["user_id"].isin(active_users)]
    ins = insiders.drop_duplicates("user_id").set_index("user_id")
    u["is_insider"] = u["user_id"].isin(ins.index)
    u["scenario"] = u["user_id"].map(ins["scenario"]) if len(ins) else None
    u["insider_start"] = u["user_id"].map(ins["start"]) if len(ins) else pd.NaT
    u["insider_end"] = u["user_id"].map(ins["end"]) if len(ins) else pd.NaT

    bad = u[u["is_insider"]].sort_values("user_id")
    good = u[~u["is_insider"]].sort_values("user_id")
    want = n_orgs * normals_per_org
    if len(good) > want:
        good = good.iloc[np.sort(rng.choice(len(good), size=want, replace=False))]
    ids = org_ids(n_orgs)

    if split == "random":
        # deal insiders round-robin from a shuffled order, so each org gets about the same number
        bad = bad.iloc[rng.permutation(len(bad))]
        good = good.iloc[rng.permutation(len(good))]
        bad_org = [ids[i % n_orgs] for i in range(len(bad))]
        offset = len(bad) % n_orgs  # continue the cycle so the totals stay balanced
        good_org = [ids[(i + offset) % n_orgs] for i in range(len(good))]
    else:
        # whole departments go to one org: order departments by size, deal to the currently smallest org
        chosen = pd.concat([bad, good])
        sizes = chosen.groupby(chosen["department"].fillna("unknown")).size().sort_values(ascending=False)
        load = {o: 0 for o in ids}
        dep_org = {}
        for dep, n in sizes.items():
            o = min(load, key=lambda k: (load[k], k))
            dep_org[dep] = o
            load[o] += int(n)
        bad_org = [dep_org[d] for d in bad["department"].fillna("unknown")]
        good_org = [dep_org[d] for d in good["department"].fillna("unknown")]

    bad = bad.assign(org_id=bad_org)
    good = good.assign(org_id=good_org)
    out = pd.concat([bad, good], ignore_index=True)
    return out[OUT_COLUMNS].sort_values(["org_id", "user_id"]).reset_index(drop=True)
