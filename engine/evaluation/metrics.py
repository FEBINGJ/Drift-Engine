"""Evaluation metrics for detectors (numpy and pandas only; no scikit-learn or scipy, which Smart App Control can block).

Day level: does the score rank days inside an insider's malicious window above all other days? (AUC, average precision)
Alert level: at an alert budget (the share of user-days allowed to alert), how many insiders are caught, how fast,
and how many false alerts do normal users get?

Phase 9 extends this with the local vs federated vs centralised comparison.
"""
from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd


def _average_ranks(x: np.ndarray) -> np.ndarray:
    """Ranks starting at 1, tied values share their average rank (numpy only, same as scipy.stats.rankdata)."""
    _, inv, cnt = np.unique(x, return_inverse=True, return_counts=True)
    return (np.cumsum(cnt) - (cnt - 1) / 2.0)[inv]


def roc_auc(scores, labels) -> float:
    """Area under the ROC curve (Mann-Whitney form, ties get average rank). NaN if only one class."""
    s = np.asarray(scores, dtype=float)
    y = np.asarray(labels).astype(bool)
    npos, nneg = int(y.sum()), int((~y).sum())
    if npos == 0 or nneg == 0:
        return float("nan")
    ranks = _average_ranks(s)
    return float((ranks[y].sum() - npos * (npos + 1) / 2) / (npos * nneg))


def average_precision(scores, labels) -> float:
    """Average precision, tie-aware (same definition as scikit-learn's)."""
    s = np.asarray(scores, dtype=float)
    y = np.asarray(labels).astype(int)
    npos = int(y.sum())
    if npos == 0:
        return float("nan")
    order = np.argsort(-s, kind="stable")
    s, y = s[order], y[order]
    tp = np.cumsum(y)
    ends = np.where(np.r_[s[1:] != s[:-1], True])[0]  # last row of each group of tied scores
    prec = tp[ends] / (ends + 1)
    rec = tp[ends] / npos
    return float(np.sum(np.diff(np.r_[0.0, rec]) * prec))


def roc_curve(scores, labels, points: int = 200):
    """(false positive rate, true positive rate) sampled over thresholds, for plotting."""
    s = np.asarray(scores, dtype=float)
    y = np.asarray(labels).astype(bool)
    thr = np.unique(np.quantile(s, np.linspace(0, 1, points)))[::-1]
    npos, nneg = max(y.sum(), 1), max((~y).sum(), 1)
    tpr = [0.0] + [float((s[y] >= t).sum() / npos) for t in thr] + [1.0]
    fpr = [0.0] + [float((s[~y] >= t).sum() / nneg) for t in thr] + [1.0]
    return np.array(fpr), np.array(tpr)


def alert_threshold(scores, budget: float) -> float:
    """Score above which `budget` (e.g. 0.01 = 1%) of the given days alert."""
    return float(np.nanquantile(np.asarray(scores, dtype=float), 1.0 - budget))


def evaluate_detector(df: pd.DataFrame, score_col: str, budget: float, windows: pd.DataFrame,
                      floor: Optional[float] = None, threshold: Optional[float] = None) -> Dict:
    """Alert-level results for one detector at one alert budget.

    df       scored user-days: user_id, date, is_insider, in_window and the score column (rows to compare on)
    windows  one row per insider: user_id, window_start (date string), used for detection delay
    floor    optional: alerts also need score > floor (used for the fixed rules, where 1.0 means "at the limit")
    threshold optional: use this fixed threshold instead of the one that gives `budget` on these days (a threshold set
             in advance, e.g. from validation days; `budget` is then only recorded)
    Detected = at least one alert on a day inside the insider's window. Delay = days from window start to the first
    alert inside the window. False alerts are counted on normal users only.
    """
    d = df[df[score_col].notna()]
    thr = alert_threshold(d[score_col].to_numpy(), budget) if threshold is None else float(threshold)
    alert = d[score_col].to_numpy() >= thr
    if floor is not None:  # a rule detector never alerts unless its limit is exceeded (score > floor), even under budget
        alert &= d[score_col].to_numpy() > floor
    d = d.assign(_alert=alert)
    ins_ids = windows["user_id"].tolist()
    res = {"budget": budget, "threshold": thr, "alert_days": int(alert.sum())}

    inw = d[(d["in_window"] == 1) & d["_alert"]]
    first = inw.groupby("user_id")["date"].min()
    delays = []
    for u, start in zip(windows["user_id"], windows["window_start"]):
        if u in first.index:
            delays.append((pd.to_datetime(first[u]) - pd.to_datetime(start)).days)
    n_ins = len(ins_ids)
    res["insiders"] = n_ins
    res["detected"] = len(delays)
    res["detection_rate"] = len(delays) / n_ins if n_ins else float("nan")
    res["median_delay_days"] = float(np.median(delays)) if delays else float("nan")
    res["mean_delay_days"] = float(np.mean(delays)) if delays else float("nan")
    res["delays"] = [int(x) for x in delays]

    normal = d[d["is_insider"] == 0]
    n_users = normal["user_id"].nunique()
    res["false_alert_days_per_normal_user_per_30_active_days"] = (
        float(normal["_alert"].sum() / max(len(normal), 1) * 30) if n_users else float("nan"))
    res["precision_of_alert_days"] = float(((d["in_window"] == 1) & d["_alert"]).sum() / max(alert.sum(), 1))
    res["day_auc"] = roc_auc(d[score_col], d["in_window"])
    res["day_ap"] = average_precision(d[score_col], d["in_window"])
    return res
