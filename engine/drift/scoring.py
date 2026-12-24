"""Turns per-feature deviations into a 0 to 100 risk score with contributing factors (Phase 3, Layer 1).

Steps for every active user-day:
  1. deviations from the user's own baseline (engine.baseline.profile): `spike` and `drift`
  2. peer check: subtract what the user's peer group did the same day (median deviation of the group), so a
     population-wide shift such as exam week cancels out and only the user who differs stands out
  3. direction: more of a count / size / share is suspicious, less is not. For hours: the first logon time counts when
     it moves either way; the last logoff and the length of the working span only count when they get LATER / LONGER
  4. group: features of one family (e.g. "E-mail") are reduced to their largest deviation, so five overlapping
     e-mail counters do not count five times
  5. combine families with a root-sum-of-squares into a raw score, separately for spike and drift
  6. risk 0 to 100 = the percentile of the day's raw score among all scored days of that organisation
     ("risk 97 means more unusual than 97% of days seen")

The percentile makes the alert threshold an explicit alert budget: risk >= 99 is the top 1% of days.
This statistical risk is Layer 1. Phase 4 adds the learned (federated autoencoder) risk model on top.
"""
from __future__ import annotations

import json
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from engine.baseline.profile import DriftConfig, compute_deviations
from engine.features.catalog import BEHAVIOUR_FEATURES, FEATURE_GROUP
from engine.features.profiles import FeatureProfile, get_profile

TWO_SIDED = {"first_logon_hour"}  # unusual in either direction; everything else only counts when it goes UP

KEYS = ["org_id", "user_id", "date"]
SIGNALS = ("spike", "drift")


def peer_adjust(Z: np.ndarray, org: np.ndarray, group: np.ndarray, date: np.ndarray, features: List[str],
                min_group: int) -> np.ndarray:
    """Subtract the peer median of each feature's deviation on the same date.

    Peers = same organisation, same group, same date. A group with fewer than `min_group` members that day falls back
    to the whole organisation; an organisation that small that day gets no adjustment.
    """
    df = pd.DataFrame(Z, columns=features)
    df["_org"], df["_grp"], df["_date"] = org, group, date
    g_med = df.groupby(["_org", "_grp", "_date"])[features].transform("median")
    g_cnt = df.groupby(["_org", "_grp", "_date"])["_org"].transform("size").to_numpy()
    o_med = df.groupby(["_org", "_date"])[features].transform("median")
    o_cnt = df.groupby(["_org", "_date"])["_org"].transform("size").to_numpy()
    use_group = (g_cnt >= min_group)[:, None]
    use_org = ((g_cnt < min_group) & (o_cnt >= min_group))[:, None]
    med = np.where(use_group, g_med.to_numpy(), np.where(use_org, o_med.to_numpy(), 0.0))
    med = np.nan_to_num(med, nan=0.0)
    return Z - med


def feature_scores(Z: np.ndarray, features: List[str], cap: float, two_sided=None) -> np.ndarray:
    """Direction rule: only increases count, except the first logon time where any change counts. Missing = 0."""
    two_sided = TWO_SIDED if two_sided is None else two_sided
    S = np.nan_to_num(Z, nan=0.0)
    two = np.array([f in two_sided for f in features])
    S = np.where(two[None, :], np.abs(S), np.maximum(S, 0.0))
    return np.minimum(S, cap)


def group_matrix(S: np.ndarray, features: List[str], group_of: Optional[Dict[str, str]] = None):
    """(n, G) largest feature score in each family, and the family names."""
    group_of = FEATURE_GROUP if group_of is None else group_of
    groups = sorted({group_of[f] for f in features})
    cols = []
    for g in groups:
        idx = [i for i, f in enumerate(features) if group_of[f] == g]
        cols.append(S[:, idx].max(axis=1))
    return np.column_stack(cols), groups


def raw_score(G: np.ndarray) -> np.ndarray:
    return np.sqrt((G ** 2).sum(axis=1))


def percentile_risk(raw: np.ndarray, scored: np.ndarray, org: np.ndarray) -> np.ndarray:
    """0 to 100 percentile of the raw score among scored days of the same organisation (NaN where not scored)."""
    risk = np.full(len(raw), np.nan)
    s = pd.Series(raw[scored])
    risk[scored] = (s.groupby(org[scored]).rank(pct=True) * 100).to_numpy()
    return risk


def _factors(rows: np.ndarray, S: np.ndarray, dev: Dict[str, np.ndarray], features: List[str], signal: str,
             top: int = 3, group_of: Optional[Dict[str, str]] = None) -> List[str]:
    """Top contributing families for each row: the strongest feature of each family, the `top` strongest families."""
    group_of = FEATURE_GROUP if group_of is None else group_of
    fam = {}
    for j, f in enumerate(features):
        fam.setdefault(group_of[f], []).append(j)
    names = list(fam)
    out = []
    for i in rows:
        best = []
        for g in names:
            idx = fam[g]
            j = idx[int(np.argmax(S[i, idx]))]
            best.append((S[i, j], j))
        items = []
        for score, j in sorted(best, reverse=True)[:top]:
            if score <= 0.5:
                continue
            f = features[j]
            if signal == "spike":
                value, base = dev["x"][i, j], dev["mu_short"][i, j]
            else:
                value, base = dev["mu_recent"][i, j], dev["mu_ref"][i, j]
            items.append({"feature": f, "group": group_of[f], "score": round(float(score), 1),
                          "value": None if np.isnan(value) else round(float(value), 2),
                          "baseline": None if np.isnan(base) else round(float(base), 2)})
        out.append(json.dumps(items))
    return out


def score_users(features: pd.DataFrame, cfg: Optional[DriftConfig] = None,
                profile: Optional[FeatureProfile] = None) -> pd.DataFrame:
    """Score every ACTIVE user-day of a feature table. Returns one row per active user-day.

    `profile` says which features the table has (a name or an engine.features.profiles.FeatureProfile); the default
    is "cert", so Phase 3 callers need no change.

    Columns: org_id, user_id, date, scored, spike_raw, drift_raw, score_raw (peer-adjusted),
             spike_raw_np, drift_raw_np, score_raw_np (same without the peer check, for comparison),
             risk (0-100, uses cfg.use_peer), signal ("spike" or "drift"), top_factors (JSON, for high-risk days).
    """
    cfg = cfg or DriftConfig()
    prof = get_profile(profile)
    feats = list(prof.behaviour)
    act = features[features["active"] == 1].sort_values(["user_id", "date"], kind="stable").reset_index(drop=True)
    out = act[KEYS].copy()
    if act.empty:
        for c in ("scored", "spike_raw", "drift_raw", "score_raw", "spike_raw_np", "drift_raw_np", "score_raw_np",
                  "risk", "signal", "top_factors"):
            out[c] = []
        return out

    X = act[feats].to_numpy(dtype=float)
    codes = pd.factorize(act["user_id"])[0]
    dev = compute_deviations(X, feats, codes, feats.index("total_events"), cfg, kinds=prof.kind_of)
    org = act["org_id"].to_numpy()
    grp = act["group"].fillna("").astype(str).to_numpy()
    date = act["date"].to_numpy()

    S_all, raw_all = {}, {}
    for sig in SIGNALS:
        Z = dev[sig]
        for peer in (False, True):
            Zp = peer_adjust(Z, org, grp, date, feats, cfg.peer_min_group) if peer else Z
            S = feature_scores(Zp, feats, cfg.z_cap, two_sided=prof.two_sided)
            G, groups = group_matrix(S, feats, prof.group_of)
            S_all[(sig, peer)], raw_all[(sig, peer)] = S, raw_score(G)

    scored = dev["scored"]
    for sig in SIGNALS:  # drift is undefined until enough history: it contributes nothing, not a fake zero risk
        for peer in (False, True):
            raw_all[(sig, peer)] = np.where(scored, raw_all[(sig, peer)], np.nan)
    out["scored"] = scored.astype(int)
    out["spike_raw_np"], out["drift_raw_np"] = raw_all[("spike", False)], raw_all[("drift", False)]
    out["spike_raw"], out["drift_raw"] = raw_all[("spike", True)], raw_all[("drift", True)]
    comb = lambda s, d: np.sqrt(np.nan_to_num(s) ** 2 + np.nan_to_num(d) ** 2)  # noqa: E731
    out["score_raw_np"] = np.where(scored, comb(out["spike_raw_np"].to_numpy(), out["drift_raw_np"].to_numpy()), np.nan)
    out["score_raw"] = np.where(scored, comb(out["spike_raw"].to_numpy(), out["drift_raw"].to_numpy()), np.nan)

    use = cfg.use_peer
    final = out["score_raw"] if use else out["score_raw_np"]
    out["risk"] = percentile_risk(final.to_numpy(), scored, org)
    sp = np.nan_to_num((out["spike_raw"] if use else out["spike_raw_np"]).to_numpy())
    dr = np.nan_to_num((out["drift_raw"] if use else out["drift_raw_np"]).to_numpy())
    out["signal"] = np.where(dr > sp, "drift", "spike")
    out.loc[~scored, "signal"] = ""

    out["top_factors"] = ""
    hi = np.where(scored & (np.nan_to_num(out["risk"].to_numpy()) >= cfg.factors_min_risk))[0]
    for sig in SIGNALS:
        rows = hi[out["signal"].to_numpy()[hi] == sig]
        if len(rows):
            out.loc[rows, "top_factors"] = _factors(rows, S_all[(sig, use)], dev, feats, sig, group_of=prof.group_of)
    return out
