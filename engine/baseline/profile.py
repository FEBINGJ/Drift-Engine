"""Each user's rolling baseline (their own "normal") and how far a day deviates from it (Phase 3, Layer 1).

Everything here uses only numpy and pandas, so it runs on a locked-down Windows laptop.

Two ways of looking at a user, both computed from the user's own ACTIVE days only (weekends and leave would
otherwise drag the baseline towards zero):

  spike  today's value against the user's last `short_window` active days (excluding today).
         Catches a sudden unusual day. The baseline adapts, so it forgets slowly.
  drift  the mean of the last `recent_window` active days against a longer reference
         (`ref_window` days that END `recent_window` days ago, so they never include the recent days).
         Catches a slow change that the short baseline would quietly absorb ("boiling frog").

Both are expressed in "daily standard deviations" of the user's own behaviour, with a small variance floor so that
a feature that is nearly always zero does not explode the first time it is non-zero.

No look-ahead: a day's numbers depend only on that day and earlier days. tests/test_drift.py checks this.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Dict, Tuple

import numpy as np

from engine.features.catalog import FEATURES

# variance added to every baseline variance, by feature kind (in the feature's own units squared)
# "rare" (Phase 3.5): a count that is normally always zero and meaningful the first time it is not (a Google-flagged
# suspicious sign-in, a first-ever country, a broad-scope app grant). A smaller floor lets one occurrence stand out
# instead of being absorbed like an ordinary count. The CERT profile does not use it, so Phase 3 results are unchanged.
FLOOR_VAR = {"count": 1.0, "rare": 0.1, "size": 0.25, "hour": 0.25, "ratio": 0.01, "context": 1.0}
KIND = {name: kind for name, _group, kind, _desc in FEATURES}


@dataclass
class DriftConfig:
    short_window: int = 30      # active days in the short baseline
    min_short: int = 14         # days of history before a user is scored (warm-up)
    recent_window: int = 14     # active days in the "recent" window of the drift measure
    min_recent: int = 7
    ref_window: int = 90        # active days in the long reference
    min_ref: int = 30
    z_cap: float = 10.0         # a single feature can contribute at most this much
    peer_min_group: int = 5     # smaller peer groups fall back to the whole organisation
    use_peer: bool = True       # subtract what the peer group did the same day
    factors_min_risk: float = 90.0  # explanations are written for days at or above this risk

    def to_dict(self) -> Dict:
        return asdict(self)


def window_stats(X: np.ndarray, row_start: np.ndarray, window: int, lag: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Mean, standard deviation and count over a trailing window, for every row and every column, in one pass.

    X          (n, f) values, NaN = missing. Rows must be sorted so each user's rows are contiguous and in date order.
    row_start  (n,) index of the first row of the user that row belongs to (windows never cross users).
    The window of row i covers rows [i - lag - window + 1, i - lag], clipped to the user's first row.
    lag=1 excludes today (a baseline); lag=0 includes today.
    """
    n, f = X.shape
    valid = ~np.isnan(X)
    X0 = np.where(valid, X, 0.0)
    zeros = np.zeros((1, f))
    c1 = np.vstack([zeros, np.cumsum(X0, axis=0)])
    c2 = np.vstack([zeros, np.cumsum(X0 * X0, axis=0)])
    cn = np.vstack([zeros, np.cumsum(valid, axis=0)])
    i = np.arange(n)
    e = i - lag
    ok = e >= row_start
    s = np.where(ok, np.maximum(e - window + 1, row_start), 0)
    e1 = np.where(ok, e + 1, 0)
    n_ = cn[e1] - cn[s]
    s1 = c1[e1] - c1[s]
    s2 = c2[e1] - c2[s]
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(n_ > 0, s1 / n_, np.nan)
        var = np.where(n_ > 1, np.maximum(s2 / n_ - mean * mean, 0.0) * n_ / (n_ - 1), 0.0)
    var = np.where(n_ > 0, var, np.nan)
    return mean, np.sqrt(var), n_


def row_starts(user_codes: np.ndarray) -> np.ndarray:
    """For rows sorted by user, the index of each row's user's first row."""
    n = len(user_codes)
    first = np.ones(n, dtype=bool)
    first[1:] = user_codes[1:] != user_codes[:-1]
    idx = np.where(first, np.arange(n), 0)
    return np.maximum.accumulate(idx)


def floors(features: list, kinds: Dict[str, str] = None) -> np.ndarray:
    kinds = KIND if kinds is None else kinds
    return np.array([FLOOR_VAR.get(kinds.get(f, "count"), 1.0) for f in features])


def compute_deviations(X: np.ndarray, features: list, user_codes: np.ndarray, count_col: int,
                       cfg: DriftConfig, kinds: Dict[str, str] = None) -> Dict[str, np.ndarray]:
    """Per-row, per-feature deviation scores (z) plus the numbers needed to explain them.

    count_col is the column of X that is never missing (total_events); its count says how many active days of
    history a row has. kinds maps feature name to kind (a feature profile's `kind_of`); default is the CERT profile.
    """
    start = row_starts(user_codes)
    fl = floors(features, kinds)

    mu_s, sd_s, n_s = window_stats(X, start, cfg.short_window, lag=1)
    spike = (X - mu_s) / np.sqrt(sd_s ** 2 + fl)
    spike = np.where(n_s >= max(cfg.min_short // 2, 3), spike, np.nan)  # per-feature guard (hour features can be sparse)
    scored = n_s[:, count_col] >= cfg.min_short
    spike[~scored] = np.nan

    mu_r, _, n_r = window_stats(X, start, cfg.recent_window, lag=0)
    mu_f, sd_f, n_f = window_stats(X, start, cfg.ref_window, lag=cfg.recent_window)
    drift = (mu_r - mu_f) / np.sqrt(sd_f ** 2 + fl)
    drift_ok = (n_r[:, count_col] >= cfg.min_recent) & (n_f[:, count_col] >= cfg.min_ref)
    drift = np.where(n_f >= max(cfg.min_ref // 2, 3), drift, np.nan)
    drift[~drift_ok] = np.nan

    cap = cfg.z_cap
    return {
        "spike": np.clip(spike, -cap, cap), "drift": np.clip(drift, -cap, cap),
        "scored": scored, "drift_ok": drift_ok,
        "x": X, "mu_short": mu_s, "mu_recent": mu_r, "mu_ref": mu_f,
    }
