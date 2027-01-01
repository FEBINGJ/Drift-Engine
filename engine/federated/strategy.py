"""Federated averaging (FedAvg) with Flower's own strategy class (Phase 5).

Every round: the server sends the global weights to each organisation, each trains on its own days and sends back its new
weights and how many days it trained on, and the server averages the weights, weighting each organisation by that number.
That is exactly `flwr.serverapp.strategy.FedAvg`. The subclass below changes one thing: it remembers the global model of
every round, so that after training we can keep the round where the organisations' own validation error was lowest
(a late round is not always the best one).
"""
from __future__ import annotations

from typing import Dict, Iterable, Optional, Tuple

from flwr.app import ArrayRecord, Message, MetricRecord
from flwr.serverapp.strategy import FedAvg


class TrackingFedAvg(FedAvg):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.round_arrays: Dict[int, ArrayRecord] = {}

    def aggregate_train(self, server_round: int, replies: Iterable[Message]) -> Tuple[Optional[ArrayRecord], Optional[MetricRecord]]:
        arrays, metrics = super().aggregate_train(server_round, replies)
        if arrays is not None:
            self.round_arrays[server_round] = arrays
        return arrays, metrics


def make_strategy(n_orgs: int) -> TrackingFedAvg:
    """Every organisation takes part in every round (3 to 5 organisations; no sampling needed)."""
    return TrackingFedAvg(fraction_train=1.0, fraction_evaluate=1.0, min_available_nodes=n_orgs,
                          min_train_nodes=n_orgs, min_evaluate_nodes=n_orgs)
