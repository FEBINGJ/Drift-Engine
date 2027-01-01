"""Local-only vs federated vs centralised on the same test days (Phase 5).

The models of the different regimes score on different scales (a local model of organisation A and one of B are different
networks), so scores are never compared across models directly. Two fair views are used:

  equal budget   each organisation's test days are turned into a percentile within that organisation (0 to 100, the same
                 "risk within my organisation" idea as Phase 3), then all organisations are pooled and the top share alerts.
  deployable     each organisation sets its own threshold BEFORE the test period (the score that 2% of its own validation
                 days exceeded) and uses it unchanged on the test days. The alert rate then comes out as it comes out.
"""
from __future__ import annotations

from typing import Dict, List, Mapping, Optional

import numpy as np
import pandas as pd

from engine.evaluation.metrics import average_precision, evaluate_detector, roc_auc


def org_percentile(scores: np.ndarray, orgs: np.ndarray) -> np.ndarray:
    """Percentile (0 to 100) of each score among the same organisation's scores in the given rows."""
    s = pd.Series(np.asarray(scores, dtype=float))
    return (s.groupby(np.asarray(orgs)).rank(pct=True, method="average") * 100.0).to_numpy()


def relative_to_threshold(scores: np.ndarray, orgs: np.ndarray, thresholds: Mapping[str, float]) -> np.ndarray:
    """score / the organisation's own threshold: 1.0 or more means 'alert'."""
    missing = sorted(set(np.asarray(orgs).tolist()) - set(thresholds))
    if missing:
        raise KeyError(f"no threshold for organisation(s) {missing}")
    thr = np.array([thresholds[o] for o in np.asarray(orgs)], dtype=float)
    return np.asarray(scores, dtype=float) / np.maximum(thr, 1e-12)


def insider_windows(test: pd.DataFrame) -> pd.DataFrame:
    """One row per insider with malicious-window days inside the test period (start = first such day)."""
    return (test[test["in_window"] == 1].groupby("user_id")["date"].min().rename("window_start").reset_index())


def summarise(test: pd.DataFrame, regimes: Mapping[str, str], thresholds: Optional[Mapping[str, Mapping[str, float]]] = None,
              budgets=(0.005, 0.01, 0.02, 0.05)) -> pd.DataFrame:
    """One row per regime and budget (equal-budget view) plus one 'deployable' row per regime when thresholds are given.

    test        test-period user-days with org_id, user_id, date, is_insider, in_window and one raw-score column per regime
    regimes     {display name: score column}
    thresholds  {display name: {org_id: threshold}}
    """
    win = insider_windows(test)
    work = test.copy()
    rows: List[Dict] = []
    for name, col in regimes.items():
        pct = f"_pct_{col}"
        work[pct] = org_percentile(work[col].to_numpy(), work["org_id"].to_numpy())
        auc, ap = roc_auc(work[pct], work["in_window"]), average_precision(work[pct], work["in_window"])
        for b in budgets:
            r = evaluate_detector(work, pct, b, win)
            rows.append({"regime": name, "view": f"equal budget {b:.1%}", "budget": b, "day_auc": auc, "day_ap": ap,
                         **{k: r[k] for k in ("insiders", "detected", "median_delay_days",
                                              "false_alert_days_per_normal_user_per_30_active_days")},
                         "alert_rate": r["alert_days"] / max(len(work), 1)})
        if thresholds and name in thresholds:
            rel = f"_rel_{col}"
            work[rel] = relative_to_threshold(work[col].to_numpy(), work["org_id"].to_numpy(), thresholds[name])
            r = evaluate_detector(work, rel, 0.02, win, threshold=1.0)
            rows.append({"regime": name, "view": "deployable (threshold from own validation days)", "budget": np.nan,
                         "day_auc": roc_auc(work[rel], work["in_window"]), "day_ap": average_precision(work[rel], work["in_window"]),
                         **{k: r[k] for k in ("insiders", "detected", "median_delay_days",
                                              "false_alert_days_per_normal_user_per_30_active_days")},
                         "alert_rate": r["alert_days"] / max(len(work), 1)})
    return pd.DataFrame(rows)
