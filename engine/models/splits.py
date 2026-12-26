"""Time-based train / validation / test split (Phase 4).

A random split would let a model see days AFTER the ones it is tested on, which flatters it. Here one global date
decides: everything before it is the past (train and validation), everything on or after it is the future (test).

      |------------- train -------------|-- validation --|-------- test --------|
                                    val_start         cutoff

  train        fit the model (and the raw scaler)
  validation   early stopping of the autoencoder, and of XGBoost when it has positive days
  test         never touched while fitting; every detector is scored here, on the same days

The cutoff is a date on the calendar for all organisations (so a federated run in Phase 5 splits every organisation
at the same moment).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Dict, Sequence

import numpy as np


@dataclass(frozen=True)
class TimeSplit:
    val_start: str   # first validation day
    cutoff: str      # first test day

    def masks(self, dates: Sequence) -> Dict[str, np.ndarray]:
        d = np.asarray(dates).astype(str)  # ISO dates compare correctly as text
        return {"train": d < self.val_start, "val": (d >= self.val_start) & (d < self.cutoff), "test": d >= self.cutoff}

    def to_dict(self) -> Dict:
        return asdict(self)


def make_split(dates: Sequence, test_frac: float = 0.4, val_frac: float = 0.15) -> TimeSplit:
    """Split by calendar position: the last `test_frac` of the distinct dates is test, the last `val_frac` of what
    remains is validation."""
    if not (0 < test_frac < 1 and 0 <= val_frac < 1):
        raise ValueError("test_frac must be in (0, 1) and val_frac in [0, 1)")
    u = np.unique(np.asarray(dates).astype(str))
    if len(u) < 10:
        raise ValueError(f"only {len(u)} distinct dates; need at least 10 for a time split")
    i_cut = min(max(int(round(len(u) * (1 - test_frac))), 2), len(u) - 1)
    i_val = min(max(int(round(i_cut * (1 - val_frac))), 1), i_cut)
    return TimeSplit(val_start=str(u[i_val]), cutoff=str(u[i_cut]))
