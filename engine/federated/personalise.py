"""Local fine-tuning of the global model, and an organisation's alert threshold (Phase 5).

After federated training every organisation holds the same global model. Fine-tuning continues training that model for a
few epochs on the organisation's OWN days, with a small learning rate and early stopping on its own validation days, so
the model leans towards how this organisation behaves. The fine-tuned model is used only if its validation error is lower
than the global model's (the same validation days that stopped the training early, so this check is mildly optimistic).
Nothing is sent anywhere.

The threshold: the score that this organisation's own validation days exceeded only 2% of the time. It is fixed BEFORE
the test period, so it is what a deployed system could really use (unlike an "alert the top 2% of the test days" budget).
"""
from __future__ import annotations

from typing import Optional, Sequence, Tuple

import numpy as np

from engine.models.autoencoder import AEConfig, Autoencoder


def fine_tune(global_params: Sequence[np.ndarray], X_train: np.ndarray, X_val: Optional[np.ndarray], cfg: AEConfig,
              epochs: int = 10, lr: float = 3e-4, patience: int = 3) -> Tuple[Autoencoder, bool]:
    """Return (model, improved). `improved` is False when the global model was kept."""
    ft_cfg = AEConfig(**{**cfg.to_dict(), "hidden": tuple(cfg.hidden), "lr": lr, "epochs": epochs, "patience": patience})
    model = Autoencoder(np.asarray(X_train).shape[1], ft_cfg)
    base = Autoencoder(np.asarray(X_train).shape[1], cfg)
    base.set_parameters(global_params)
    if X_val is None or len(X_val) == 0:
        raise ValueError("fine-tuning needs the organisation's validation days (to stop early and to check it did not get worse)")
    before = float(base.errors(X_val).mean())
    model.fit(X_train, X_val, epochs=epochs, init_params=global_params)
    after = float(model.errors(X_val).mean())
    if after < before:
        return model, True
    return base, False


def validation_threshold(val_scores: np.ndarray, alert_rate: float = 0.02) -> float:
    """Score exceeded by `alert_rate` of the organisation's validation days."""
    s = np.asarray(val_scores, dtype=float)
    s = s[np.isfinite(s)]
    if len(s) == 0:
        raise ValueError("no validation scores to set a threshold from")
    return float(np.quantile(s, 1.0 - alert_rate))
