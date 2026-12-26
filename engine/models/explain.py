"""Contributing factors for an autoencoder score (Phase 4).

The score is the mean squared reconstruction error over the input columns, so the error splits exactly into the
columns: "how much of this day's score came from each behaviour". Columns are summed into families (the same families
as Phase 3: "E-mail", "Web", "USB / devices", ...) and the biggest few are reported, in the same JSON shape idea as
the Phase 3 `top_factors`:

    [{"feature": "email_count", "group": "E-mail", "signal": "spike", "share": 0.61, "value": 0.93, "expected": 0.04}, ...]

share     this family's part of the day's total error (0 to 1); with direction="above" only the part where the day
          was higher than the model expected is counted
value     what the model was given for the family's strongest column (personal representation: square root of deviation / 10;
          raw representation: standardised value)
expected  what the model rebuilt it as, i.e. what it considers normal for a day that looks like the rest
signal    "spike" or "drift" for the personal representation, "" for raw
"""
from __future__ import annotations

import json
from typing import List, Sequence

import numpy as np

from engine.models.representation import Column


def top_factors(X: np.ndarray, recon: np.ndarray, columns: Sequence[Column], rows: Sequence[int], top: int = 3,
                min_share: float = 0.05, direction: str = "both") -> List[str]:
    """JSON text of the top `top` families (share of the error >= min_share) for each requested row.

    direction "both"   every column counts, whichever way the model missed (right for the raw input, where a quiet day
                       can be unusual too)
              "above"  only columns where the day was HIGHER than the model expected count. Use this for the personal
                       input: Phase 3 only treats increases as suspicious, and "this behaviour was absent" is not a
                       reason to flag a day. Shares are then shares of the "higher than expected" error.
    """
    if direction not in ("both", "above"):
        raise ValueError("direction must be 'both' or 'above'")
    X, recon = np.asarray(X, dtype=float), np.asarray(recon, dtype=float)
    diff = X - recon
    err = (np.maximum(diff, 0.0) if direction == "above" else diff) ** 2
    fam: dict = {}
    for j, c in enumerate(columns):
        fam.setdefault(c.group, []).append(j)
    out = []
    for i in rows:
        total = float(err[i].sum())
        items = []
        if total > 0:
            parts = []
            for g, idx in fam.items():
                share = float(err[i, idx].sum() / total)
                j = idx[int(np.argmax(err[i, idx]))]
                parts.append((share, j, g))
            for share, j, g in sorted(parts, reverse=True)[:top]:
                if share < min_share:
                    continue
                c = columns[j]
                items.append({"feature": c.feature, "group": g, "signal": c.signal, "share": round(share, 2),
                              "value": round(float(X[i, j]), 2), "expected": round(float(recon[i, j]), 2)})
        out.append(json.dumps(items))
    return out


def families_of(columns: Sequence[Column]) -> List[str]:
    return sorted({c.group for c in columns})


def family_errors(err: np.ndarray, columns: Sequence[Column]) -> np.ndarray:
    """(n, G) summed squared error of each family, in the order of `families_of(columns)`."""
    fams = families_of(columns)
    return np.column_stack([err[:, [j for j, c in enumerate(columns) if c.group == g]].sum(axis=1) for g in fams])
