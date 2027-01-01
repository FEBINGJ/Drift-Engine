"""One autoencoder per organisation, trained on that organisation's own history (Phase 6c).

This is the Phase 4 model wrapped for use inside the backend: it takes the personal-deviation view of each active user-day
(`Frame.personal("sqrt")`, the input that did best in Phase 4), trains on the organisation's own days, and keeps the
weights so later scoring runs can reuse them without retraining.

  * Training is unsupervised: no labels, no alerts and no admin decisions are used.
  * Validation days are the LAST days of the history (a time split, never random), so the early-stopping check asks "can the
    model rebuild days it has not seen yet", the question that matters when new days arrive after training.
  * An optional starting point (`init_params`) is a federated global model from Phase 5: the model is then only fine-tuned
    for a few epochs and the global model is kept if fine-tuning does not lower the error on the organisation's own days.
  * The model is saved as plain arrays in an .npz (no pickle): a stored model cannot run code when it is loaded.

No database here: the backend stores `to_bytes()` and hands the bytes back to `from_bytes()`.
"""
from __future__ import annotations

import hashlib
import io
import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from engine.models.autoencoder import AEConfig, Autoencoder
from engine.models.representation import Column, Frame

TRANSFORM = "sqrt"
FORMAT = 1


class NotEnoughHistory(ValueError):
    """The organisation's history is too small to train a model that means anything."""


@dataclass
class OrgModel:
    params: List[np.ndarray]
    cfg: AEConfig
    n_inputs: int
    features: List[str]               # the behaviour features the inputs were built from, in order
    stats: Dict[str, Any] = field(default_factory=dict)

    # ------------------------------------------------------------------ identity
    def signature(self) -> str:
        """Changes whenever the inputs would mean something different (other features, order or transform)."""
        text = json.dumps({"features": self.features, "transform": TRANSFORM, "n": self.n_inputs, "format": FORMAT})
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    @staticmethod
    def signature_for(features: Sequence[str], n_inputs: int) -> str:
        return OrgModel([], AEConfig(), n_inputs, list(features)).signature()

    # ------------------------------------------------------------------ use
    def autoencoder(self) -> Autoencoder:
        ae = Autoencoder(self.n_inputs, self.cfg)
        ae.set_parameters(self.params)
        ae.net.eval()
        return ae

    def errors(self, P: np.ndarray) -> np.ndarray:
        return self.autoencoder().score(P)

    # ------------------------------------------------------------------ saving (arrays only, no pickle)
    def to_bytes(self) -> bytes:
        meta = {"format": FORMAT, "cfg": self.cfg.to_dict(), "n_inputs": self.n_inputs, "features": self.features,
                "stats": self.stats, "n_params": len(self.params)}
        buf = io.BytesIO()
        np.savez_compressed(buf, meta=np.array(json.dumps(meta)), **{f"p{i}": a for i, a in enumerate(self.params)})
        return buf.getvalue()

    @classmethod
    def from_bytes(cls, blob: bytes) -> "OrgModel":
        z = np.load(io.BytesIO(blob), allow_pickle=False)
        meta = json.loads(str(z["meta"]))
        if meta.get("format") != FORMAT:
            raise ValueError(f"unknown model format {meta.get('format')}")
        params = [np.asarray(z[f"p{i}"], dtype=np.float32) for i in range(int(meta["n_params"]))]
        return cls(params, AEConfig.from_dict(meta["cfg"]), int(meta["n_inputs"]), list(meta["features"]), meta.get("stats", {}))


def split_by_time(dates: np.ndarray, rows: np.ndarray, val_fraction: float = 0.15, min_val_days: int = 3):
    """Boolean masks (train, val) over `rows` (a boolean mask of the days to use): the last days become validation."""
    d = np.asarray(dates)
    days = np.unique(d[rows])
    if len(days) < min_val_days + 3:
        raise NotEnoughHistory(f"only {len(days)} different days with scores; at least {min_val_days + 3} are needed")
    n_val = max(min_val_days, int(round(len(days) * val_fraction)))
    cut = days[len(days) - n_val]
    return rows & (d < cut), rows & (d >= cut)


def train_org_model(frame: Frame, cfg: Optional[AEConfig] = None, init: Optional[Autoencoder] = None,
                    min_user_days: int = 500, min_users: int = 10, min_days: int = 21,
                    val_fraction: float = 0.15) -> OrgModel:
    """Train on the frame's scored days. Raises NotEnoughHistory (with the numbers) when the history is too small.

    init  an already trained model of the SAME shape (a federated global model): it is fine-tuned instead of training from
          scratch, and kept as it is if fine-tuning does not help on this organisation's validation days.
    """
    scored = np.asarray(frame.scored, dtype=bool)
    keys = frame.keys
    n_rows = int(scored.sum())
    users = int(keys.loc[scored, "user_id"].nunique()) if n_rows else 0
    days = int(keys.loc[scored, "date"].nunique()) if n_rows else 0
    problems = []
    if n_rows < min_user_days:
        problems.append(f"{n_rows} scored user-days (need {min_user_days})")
    if users < min_users:
        problems.append(f"{users} users with scores (need {min_users})")
    if days < min_days:
        problems.append(f"{days} days with scores (need {min_days})")
    if problems:
        raise NotEnoughHistory("not enough history yet: " + "; ".join(problems))

    P = frame.personal(TRANSFORM).astype(np.float32)
    train_m, val_m = split_by_time(keys["date"].to_numpy(), scored, val_fraction)
    cfg = cfg or AEConfig()
    stats: Dict[str, Any] = {"train_days": int(train_m.sum()), "val_days": int(val_m.sum()), "users": users,
                             "first_date": str(keys.loc[scored, "date"].min())[:10],
                             "last_date": str(keys.loc[scored, "date"].max())[:10], "init": "scratch"}
    if init is not None:
        from engine.federated.personalise import fine_tune
        if init.n_inputs != P.shape[1]:
            raise ValueError(f"the starting model takes {init.n_inputs} inputs but this organisation's data has {P.shape[1]}")
        model, improved = fine_tune(init.get_parameters(), P[train_m], P[val_m], init.cfg)
        hist = model.history if improved else {}
        stats.update(init="federated", fine_tune_improved=bool(improved), epochs_run=int(hist.get("epochs_run", 0)),
                     stopped_early=bool(hist.get("stopped_early", False)))
        cfg = model.cfg
    else:
        model = Autoencoder(P.shape[1], cfg)
        hist = model.fit(P[train_m], P[val_m])
        stats.update(epochs_run=int(hist["epochs_run"]), stopped_early=bool(hist["stopped_early"]))
    stats["val_error"] = float(model.errors(P[val_m]).mean())
    stats["train_error"] = float(model.errors(P[train_m]).mean())
    return OrgModel(model.get_parameters(), cfg, int(P.shape[1]), list(frame.features), stats)


def columns_of(frame: Frame) -> List[Column]:
    return frame.personal_columns()
