"""Comparison models: Isolation Forest (unsupervised) and XGBoost (supervised) (Phase 4).

Both take the same input matrices as the autoencoder, so the comparison is about the model, not the data.

  Isolation Forest  unsupervised, like the autoencoder: it never sees labels. Days that are easy to isolate with random
                    cuts are unusual. Score = higher is more unusual.
  XGBoost           supervised: it is TOLD which training days were inside an insider's malicious window. That is a
                    privilege a real deployment rarely has (labels are scarce and arrive late), so it is a reference,
                    not a like-for-like competitor. It learns from labelled days of the training period only; the
                    validation and test periods are never used. An insider whose malicious window began in the training
                    period is one XGBoost has already SEEN, so its test results say little about catching a NEW insider.

scikit-learn and xgboost are imported only when a model is fitted.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple

import numpy as np


def fit_isolation_forest(X_train: np.ndarray, n_estimators: int = 200, seed: int = 7, max_samples: int = 4096):
    from sklearn.ensemble import IsolationForest
    X = np.asarray(X_train, dtype=float)
    if len(X) == 0:
        raise ValueError("no training rows")
    model = IsolationForest(n_estimators=n_estimators, max_samples=min(max_samples, len(X)), random_state=seed, n_jobs=1)
    return model.fit(X)


def isolation_scores(model, X: np.ndarray) -> np.ndarray:
    """Higher = more unusual (scikit-learn's score_samples is higher for NORMAL points, so it is negated)."""
    return -model.score_samples(np.asarray(X, dtype=float))


def fit_xgboost(X_train: np.ndarray, y_train: np.ndarray, seed: int = 7, min_positives: int = 10) -> Tuple[object, Dict]:
    """Gradient-boosted trees on the labelled days of the TRAINING period. Returns (model, info).

    The classes are very unbalanced (a few malicious days among thousands), so positives are weighted up. A fixed
    number of trees is used: with only a few insiders, early stopping on validation days stopped after one tree.
    Validation and test days are never given to it.
    """
    from xgboost import XGBClassifier
    X = np.asarray(X_train, dtype=float)
    y = np.asarray(y_train).astype(int)
    n_pos, n_neg = int(y.sum()), int((y == 0).sum())
    info = {"train_rows": int(len(y)), "train_positives": n_pos}
    if n_pos < min_positives or n_neg == 0:
        raise ValueError(f"XGBoost needs at least {min_positives} labelled malicious days to learn from: found {n_pos} "
                         f"positive and {n_neg} normal days in the training period (the insiders' windows start after "
                         f"it, or the period is too short)")
    weight = float(min(n_neg / max(n_pos, 1), 200.0))
    model = XGBClassifier(n_estimators=300, max_depth=4, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
                          scale_pos_weight=weight, min_child_weight=1, random_state=seed, n_jobs=1, tree_method="hist")
    model.fit(X, y, verbose=False)
    info["scale_pos_weight"] = round(weight, 1)
    return model, info


def xgboost_scores(model, X: np.ndarray) -> np.ndarray:
    return model.predict_proba(np.asarray(X, dtype=float))[:, 1]
