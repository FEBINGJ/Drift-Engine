"""PyTorch autoencoder: the main learned risk model (Phase 4).

Idea: train a small network to rebuild a user-day from a squeezed-down summary of itself. It only ever sees ordinary
days, so it gets good at rebuilding ordinary days. A day it cannot rebuild well is unusual. The score is the
reconstruction error; the error per input column says WHICH behaviour was hard to rebuild (see explain.py).

    n_inputs -> 128 -> 64 -> 16 (latent) -> 64 -> 128 -> n_inputs      ReLU between layers, linear summary and output, MSE loss

Training is unsupervised: labels are never used. The network is trained on every training day (a few of those days
may be an insider's; in real life nobody knows, and the squeeze keeps the network from simply memorising them).

Built to be federated (Phase 5): `get_parameters()` returns a list of numpy arrays, `set_parameters()` loads one, and
`fit(..., init_params=...)` starts local training from the global weights. That is exactly what a Flower client needs.

torch is imported only when a model is created, so importing this module never needs it.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np


@dataclass
class AEConfig:
    hidden: Tuple[int, ...] = (128, 64)
    latent: int = 16
    lr: float = 1e-3
    weight_decay: float = 1e-5
    batch_size: int = 512
    epochs: int = 100
    patience: int = 10          # stop when the validation loss has not improved for this many epochs
    seed: int = 7

    def to_dict(self) -> Dict:
        d = asdict(self)
        d["hidden"] = list(self.hidden)
        return d

    @classmethod
    def from_dict(cls, d: Dict) -> "AEConfig":
        d = dict(d)
        d["hidden"] = tuple(d.get("hidden", (128, 64)))
        return cls(**d)


def _torch():
    try:
        import torch
    except ImportError as e:  # pragma: no cover
        raise ImportError("PyTorch is needed for the autoencoder: python -m pip install torch") from e
    return torch


class Autoencoder:
    def __init__(self, n_inputs: int, cfg: Optional[AEConfig] = None):
        torch = _torch()
        self.cfg = cfg or AEConfig()
        self.n_inputs = int(n_inputs)
        sizes = [self.n_inputs, *self.cfg.hidden, self.cfg.latent]
        up = [self.cfg.latent, *reversed(self.cfg.hidden), self.n_inputs]
        with torch.random.fork_rng(devices=[]):  # same seed -> same starting weights, global RNG state untouched
            torch.manual_seed(self.cfg.seed)
            layers = []
            for chain in (list(zip(sizes[:-1], sizes[1:])), list(zip(up[:-1], up[1:]))):  # encoder, then decoder
                for k, (a, b) in enumerate(chain):
                    layers.append(torch.nn.Linear(a, b))
                    if k < len(chain) - 1:  # ReLU between layers; none after the 16-number summary or the output
                        layers.append(torch.nn.ReLU())
            self.net = torch.nn.Sequential(*layers)
        self.history: Dict = {}
        self._fits = 0  # number of fit() calls, so repeated calls (federated rounds) shuffle differently

    # ------------------------------------------------------------------ weights (for federated learning)
    def get_parameters(self) -> List[np.ndarray]:
        return [p.detach().cpu().numpy().copy() for p in self.net.state_dict().values()]

    def set_parameters(self, params: Sequence[np.ndarray]) -> None:
        torch = _torch()
        keys = list(self.net.state_dict().keys())
        if len(params) != len(keys):
            raise ValueError(f"expected {len(keys)} parameter arrays, got {len(params)}")
        state = {}
        for k, v in zip(keys, params):
            want = tuple(self.net.state_dict()[k].shape)
            if tuple(np.shape(v)) != want:
                raise ValueError(f"parameter {k}: expected shape {want}, got {tuple(np.shape(v))}")
            state[k] = torch.tensor(np.asarray(v), dtype=torch.float32)
        self.net.load_state_dict(state)

    # ------------------------------------------------------------------ training
    def fit(self, X_train: np.ndarray, X_val: Optional[np.ndarray] = None, epochs: Optional[int] = None,
            init_params: Optional[Sequence[np.ndarray]] = None, verbose: bool = False) -> Dict:
        """Train on X_train (rows = user-days). With X_val the best epoch on validation loss is kept (early stopping).

        epochs       overrides cfg.epochs (a federated client passes its small number of local epochs)
        init_params  start from these weights (the global model) instead of the current ones
        """
        torch = _torch()
        cfg = self.cfg
        if init_params is not None:
            self.set_parameters(init_params)
        Xt = torch.tensor(np.asarray(X_train, dtype=np.float32))
        if len(Xt) == 0:
            raise ValueError("no training rows")
        Xv = torch.tensor(np.asarray(X_val, dtype=np.float32)) if X_val is not None and len(X_val) else None
        opt = torch.optim.Adam(self.net.parameters(), lr=cfg.lr, weight_decay=cfg.weight_decay)
        loss_fn = torch.nn.MSELoss()
        n_epochs = cfg.epochs if epochs is None else int(epochs)
        self._fits += 1
        hist = {"train": [], "val": [], "best_epoch": None,  # best_epoch counts from 0
                "epochs_run": 0, "stopped_early": False}
        best, best_params, bad = np.inf, None, 0
        for ep in range(n_epochs):
            self.net.train()
            gen = torch.Generator().manual_seed(cfg.seed * 1_000_003 + self._fits * 1009 + ep)
            order = torch.randperm(len(Xt), generator=gen)
            total = 0.0
            for i in range(0, len(Xt), cfg.batch_size):
                xb = Xt[order[i:i + cfg.batch_size]]
                opt.zero_grad()
                loss = loss_fn(self.net(xb), xb)
                loss.backward()
                opt.step()
                total += float(loss.item()) * len(xb)
            hist["train"].append(total / len(Xt))
            hist["epochs_run"] = ep + 1
            if Xv is not None:
                self.net.eval()
                with torch.no_grad():
                    v = float(loss_fn(self.net(Xv), Xv).item())
                hist["val"].append(v)
                if v < best - 1e-9:
                    best, bad, hist["best_epoch"] = v, 0, ep
                    best_params = self.get_parameters()
                else:
                    bad += 1
                    if bad >= cfg.patience:
                        hist["stopped_early"] = True
                        if verbose:
                            print(f"    early stop at epoch {ep + 1}")
                        break
            if verbose and (ep % 10 == 0 or ep == n_epochs - 1):
                print(f"    epoch {ep + 1:3d}  train {hist['train'][-1]:.5f}" +
                      (f"  val {hist['val'][-1]:.5f}" if hist["val"] else ""))
        if best_params is not None:
            self.set_parameters(best_params)
        self.net.eval()
        self.history = hist
        return hist

    # ------------------------------------------------------------------ scoring
    def reconstruct(self, X: np.ndarray) -> np.ndarray:
        torch = _torch()
        self.net.eval()
        out = []
        with torch.no_grad():
            Xt = torch.tensor(np.asarray(X, dtype=np.float32))
            for i in range(0, len(Xt), 8192):
                out.append(self.net(Xt[i:i + 8192]).numpy())
        return np.vstack(out) if out else np.zeros((0, self.n_inputs), dtype=np.float32)

    def errors(self, X: np.ndarray) -> np.ndarray:
        """(n, d) squared reconstruction error of every input column."""
        X = np.asarray(X, dtype=np.float32)
        return (self.reconstruct(X) - X) ** 2

    def score(self, X: np.ndarray) -> np.ndarray:
        """One number per row: mean squared reconstruction error. Higher = harder to rebuild = more unusual."""
        return self.errors(X).mean(axis=1)

    # ------------------------------------------------------------------ saving
    def save(self, path: str) -> None:
        torch = _torch()
        torch.save({"n_inputs": self.n_inputs, "cfg": self.cfg.to_dict(), "state": self.net.state_dict()}, path)

    @classmethod
    def load(cls, path: str) -> "Autoencoder":
        torch = _torch()
        blob = torch.load(path, map_location="cpu", weights_only=True)
        m = cls(blob["n_inputs"], AEConfig.from_dict(blob["cfg"]))
        m.net.load_state_dict(blob["state"])
        m.net.eval()
        return m
