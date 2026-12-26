"""The two ways a user-day is shown to a model (Phase 4).

  raw       the day's 31 behaviour numbers: log(1 + x) for counts, sizes and rare events, then standardised with the
            TRAINING days' mean and spread. This is what a generic anomaly detector would see. It knows nothing about
            who the user is, so a heavy but normal user looks unusual every day.
  personal  the Phase 3 deviation of the day from the user's OWN baseline, after the peer check and the direction
            rule: 31 "spike" numbers and 31 "drift" numbers, each between 0 and 1 (the Phase 3 cap of 10 divided out).
            0 means "as usual for this person and peers", 1 means "at or beyond the cap"; a square root then spreads
            the many small values out (see Frame.personal). No scaling step is needed,
            so every organisation produces numbers on the same scale (this is what makes federated training in
            Phase 5 sensible).

Both are built from the same ACTIVE user-days that Phase 3 scores (`scored == 1`), so every model, and the Phase 3
engine, is compared on exactly the same days.

No look-ahead: a row's personal numbers use only that day and earlier days (Phase 3 guarantees this; the same-day peer
median uses other users on the same date only). The raw scaler is fitted on training days only.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from engine.baseline.profile import DriftConfig, compute_deviations
from engine.drift.scoring import KEYS, SIGNALS, feature_scores, peer_adjust
from engine.features.profiles import FeatureProfile, get_profile

LOG_KINDS = ("count", "size", "rare")
PERSONAL_TRANSFORMS = ("sqrt", "none")
CLIP = 10.0


@dataclass(frozen=True)
class Column:
    """One input column of a model: which feature, which signal ('' for raw), which family."""
    name: str
    feature: str
    signal: str
    group: str


@dataclass
class Frame:
    """All active user-days of a feature table with both representations (rows sorted by user and date)."""
    keys: pd.DataFrame            # org_id, user_id, date, group
    scored: np.ndarray            # bool, the days Phase 3 scores
    raw: np.ndarray               # (n, F) behaviour values, NaN = missing
    spike: np.ndarray             # (n, F) peer-adjusted, directional, capped at cfg.z_cap
    drift: np.ndarray             # (n, F) same for the drift signal
    features: List[str]
    profile: FeatureProfile
    cfg: DriftConfig

    @property
    def n(self) -> int:
        return len(self.keys)

    def raw_columns(self) -> List[Column]:
        g = self.profile.group_of
        return [Column(f, f, "", g[f]) for f in self.features]

    def personal_columns(self) -> List[Column]:
        g = self.profile.group_of
        return [Column(f"{f}|{s}", f, s, g[f]) for s in SIGNALS for f in self.features]

    def personal(self, transform: str = "sqrt") -> np.ndarray:
        """(n, 2F) in [0, 1]: spike block then drift block.

        transform "sqrt" (default) takes the square root of the 0-to-1 deviations. Most deviations are close to 0 and
        a plain 0-to-1 scale leaves the autoencoder almost nothing to learn from (it stops improving after two epochs);
        the square root spreads the small deviations out, so the network learns what a typical day looks like. "none"
        keeps the plain scale (the choice is recorded by step 1 so it can be compared).
        """
        if transform not in PERSONAL_TRANSFORMS:
            raise ValueError(f"transform must be one of {PERSONAL_TRANSFORMS}")
        P = np.hstack([self.spike, self.drift]) / self.cfg.z_cap
        return np.sqrt(P) if transform == "sqrt" else P


def build_frame(features: pd.DataFrame, cfg: Optional[DriftConfig] = None,
                profile: Optional[FeatureProfile] = None) -> Frame:
    """Run the Phase 3 deviation steps (without the final grouping and percentile) and keep the per-feature numbers."""
    cfg = cfg or DriftConfig()
    prof = get_profile(profile)
    feats = list(prof.behaviour)
    act = features[features["active"] == 1].sort_values(["user_id", "date"], kind="stable").reset_index(drop=True)
    keys = act[KEYS].copy()
    keys["group"] = act["group"].fillna("").astype(str).to_numpy()
    if act.empty:
        z = np.zeros((0, len(feats)))
        return Frame(keys, np.zeros(0, dtype=bool), z, z, z, feats, prof, cfg)
    X = act[feats].to_numpy(dtype=float)
    codes = pd.factorize(act["user_id"])[0]
    dev = compute_deviations(X, feats, codes, feats.index("total_events"), cfg, kinds=prof.kind_of)
    org, grp, date = act["org_id"].to_numpy(), keys["group"].to_numpy(), act["date"].to_numpy()
    S = {}
    for sig in SIGNALS:
        Z = peer_adjust(dev[sig], org, grp, date, feats, cfg.peer_min_group) if cfg.use_peer else dev[sig]
        S[sig] = feature_scores(Z, feats, cfg.z_cap, two_sided=prof.two_sided)
    return Frame(keys, np.asarray(dev["scored"], dtype=bool), X, S["spike"], S["drift"], feats, prof, cfg)


class RawScaler:
    """log(1 + x) for counts / sizes / rare events, then (x - mean) / spread with numbers from TRAINING days only."""

    def __init__(self, features: List[str], kinds: Dict[str, str]):
        self.features = list(features)
        self.log = np.array([kinds.get(f, "count") in LOG_KINDS for f in self.features])
        self.mean: Optional[np.ndarray] = None
        self.scale: Optional[np.ndarray] = None

    def _log(self, X: np.ndarray) -> np.ndarray:
        return np.where(self.log[None, :], np.log1p(np.maximum(X, 0.0)), X)

    def fit(self, X: np.ndarray) -> "RawScaler":
        L = self._log(np.asarray(X, dtype=float))
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # an all-missing column: handled just below
            mean = np.nanmean(L, axis=0)
            sd = np.nanstd(L, axis=0)
        self.mean = np.nan_to_num(mean, nan=0.0)
        self.scale = np.where(np.nan_to_num(sd, nan=0.0) < 1e-6, 1.0, sd)  # a constant feature must not explode later
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        if self.mean is None:
            raise RuntimeError("RawScaler.fit must be called first")
        Z = (self._log(np.asarray(X, dtype=float)) - self.mean) / self.scale
        return np.clip(np.nan_to_num(Z, nan=0.0), -CLIP, CLIP)  # a missing value becomes "typical" (0)

    def to_dict(self) -> Dict:
        return {"features": self.features, "log": self.log.tolist(), "mean": self.mean.tolist(),
                "scale": self.scale.tolist()}

    @classmethod
    def from_dict(cls, d: Dict) -> "RawScaler":
        s = cls(d["features"], {})
        s.log = np.array(d["log"], dtype=bool)
        s.mean, s.scale = np.array(d["mean"]), np.array(d["scale"])
        return s
