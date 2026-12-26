"""The "fixed rules" detector: what most monitoring tools do, used as the comparison for the drift engine.

Every user is held to the same limit per feature: the organisation-wide 99th percentile of that feature on active days
(never below a minimum, so rare features alert on their first real occurrence). The score of a day is the largest
ratio value / limit over all features; a day alerts when any feature exceeds its limit (score > 1).

This is a deliberately fair opponent: the limits are fitted on whatever table is passed in (Phase 3: the whole data set, which even favours the rules slightly; Phase 4: the training period only),
and there is no personal baseline and no peer check. Its weakness is the point: one limit for everyone cannot tell a
heavy normal user from a quiet user who suddenly changes.
"""
from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd

from engine.features.catalog import BEHAVIOUR_FEATURES, HOUR_FEATURES
from engine.features.profiles import FeatureProfile, get_profile

MIN_LIMIT = {"count": 1.0, "size": 1.0, "ratio": 0.5, "rare": 0.5}  # rare: any occurrence exceeds the limit
RULE_FEATURES = [f for f in BEHAVIOUR_FEATURES if f not in HOUR_FEATURES]


def fit_limits(features: pd.DataFrame, q: float = 0.99, profile: Optional[FeatureProfile] = None) -> Dict[str, float]:
    """One limit per feature. `profile` picks the features (default "cert"); hour features never get a rule."""
    prof = get_profile(profile)
    names = [f for f in prof.behaviour if f not in prof.hour_features]
    act = features[features["active"] == 1]
    out = {}
    for f in names:
        lim = float(act[f].quantile(q)) if len(act) else 1.0
        out[f] = max(lim, MIN_LIMIT.get(prof.kind_of.get(f, "count"), 1.0))
    return out


def rule_scores(features: pd.DataFrame, limits: Dict[str, float]) -> pd.DataFrame:
    """Rule score per active user-day: max over features of value / limit."""
    act = features[features["active"] == 1]
    names = list(limits)  # the features the limits were fitted for, in the same order
    ratios = np.column_stack([act[f].to_numpy(dtype=float) / limits[f] for f in names])
    out = act[["org_id", "user_id", "date"]].copy()
    out["rule_score"] = np.nanmax(ratios, axis=1)
    out["rule_features"] = [", ".join(names[j] for j in np.where(r > 1)[0]) for r in ratios]
    return out.reset_index(drop=True)
