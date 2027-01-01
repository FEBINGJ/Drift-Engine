"""One organisation's side of federated learning (Phase 5), written as Flower message handlers.

The organisation's data never leaves this object. What goes out:
  train      the new weights (a list of arrays, same shapes as the global model) and two numbers:
             how many days it trained on and its average training error
  evaluate   one number: the error of the received global model on the organisation's own validation days (and the count)

`OrgClient.__call__(message)` has the same shape as a Flower ClientApp handler (message in, reply message out), so the same
class can later sit behind a real Flower SuperNode.
"""
from __future__ import annotations

from typing import Optional

import numpy as np
from flwr.app import ArrayRecord, Message, MessageType, MetricRecord, RecordDict

from engine.models.autoencoder import AEConfig, Autoencoder


class OrgClient:
    def __init__(self, org_id: str, X_train: np.ndarray, X_val: Optional[np.ndarray], cfg: AEConfig, local_epochs: int = 2):
        self.org_id = org_id
        self._X_train = np.asarray(X_train, dtype=np.float32)
        self._X_val = None if X_val is None else np.asarray(X_val, dtype=np.float32)
        self.cfg = cfg
        self.local_epochs = int(local_epochs)
        self.model = Autoencoder(self._X_train.shape[1], cfg)  # kept between rounds so shuffling differs each round

    @property
    def n_train(self) -> int:
        return len(self._X_train)

    def train(self, msg: Message) -> Message:
        arrays = msg.content["arrays"].to_numpy_ndarrays()
        config = msg.content["config"] if "config" in msg.content else {}
        epochs = int(config.get("local-epochs", self.local_epochs))
        hist = self.model.fit(self._X_train, None, epochs=epochs, init_params=arrays)
        reply = RecordDict({"arrays": ArrayRecord(self.model.get_parameters()),
                            "metrics": MetricRecord({"num-examples": self.n_train, "train_loss": float(hist["train"][-1])})})
        return Message(content=reply, reply_to=msg)

    def evaluate(self, msg: Message) -> Message:
        self.model.set_parameters(msg.content["arrays"].to_numpy_ndarrays())
        if self._X_val is None or len(self._X_val) == 0:
            raise ValueError(f"{self.org_id} has no validation days to evaluate on")
        X = self._X_val
        loss = float(self.model.errors(X).mean())
        reply = RecordDict({"metrics": MetricRecord({"num-examples": int(len(X)), "eval_loss": loss})})
        return Message(content=reply, reply_to=msg)

    def __call__(self, msg: Message) -> Message:
        if msg.metadata.message_type == MessageType.TRAIN:
            return self.train(msg)
        if msg.metadata.message_type == MessageType.EVALUATE:
            return self.evaluate(msg)
        raise ValueError(f"unsupported message type {msg.metadata.message_type!r}")
